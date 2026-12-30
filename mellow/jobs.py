"""Download job queue — worker pool, per-job cancel, reordering, persistence.

The manager owns a small pool of worker threads (MAX_DOWNLOAD_WORKERS); how
many may run downloads at once is the `download_workers` config value, read
live so changing it applies to already-queued work. Every SSE event emitted
through a job is tagged with `job_id`/`job_type`/`job_label` so the frontend
can attribute progress when more than one download is active.

Unfinished jobs (running or queued) are persisted to QUEUE_STATE_PATH so a
restart can offer to resume them.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from . import analytics, errors, power, vault
from .config import download_root, load_config, update_config, write_atomic
from .constants import (
    DEFAULT_DOWNLOAD_WORKERS,
    DEFAULT_SCHEDULE_START,
    JOB_HISTORY_KEEP,
    MAX_DOWNLOAD_WORKERS,
    PLAYLIST_ITEMS_KEEP,
    STALE_PART_DAYS,
    SYNC_REPORT_ITEMS_KEEP,
    WORKER_POLL_SECS,
)
from .lazy import LazyModule

# yt-dlp comes with it: loaded when a job first runs (mellow/lazy.py)
downloader = LazyModule("mellow.downloader")
playlist_file = LazyModule("mellow.playlist_file")

log = logging.getLogger(__name__)

QUEUE_STATE_PATH = Path.home() / ".mellow_dlp_queue.json"

_PERSIST_KEYS = ("id", "type", "label", "url", "multi_urls",
                 "output_dir", "opts", "library_id", "sync_path", "not_before", "folder_there",
                 "playlist")
# Internal fields stripped from /api/queue/status responses
PUBLIC_SKIP_KEYS = ("opts", "multi_urls", "cancel_event", "_t0", "stopped", "folder_there", "playlist")

TERMINAL_STATUSES = ("complete", "failed", "cancelled")
# SSE events that end a job; the UI expects exactly one per job
TERMINAL_EVENTS = ("complete", "error", "cancelled")


def next_time_of_day(hhmm: str, now: float | None = None) -> float:
    """Epoch seconds of the next local HH:MM (later today, else tomorrow).

    An unreadable value falls back to the default start time.
    """
    try:
        hour, minute = (int(x) for x in str(hhmm).split(":"))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError(hhmm)
    except ValueError:
        hour, minute = (int(x) for x in DEFAULT_SCHEDULE_START.split(":"))
    now_dt = datetime.fromtimestamp(now if now is not None else time.time())
    target = now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now_dt:
        target += timedelta(days=1)
    return target.timestamp()


def configured_workers() -> int:
    """Live-read the concurrency limit from config, clamped to the pool size."""
    try:
        n = int(load_config().get("download_workers", DEFAULT_DOWNLOAD_WORKERS))
    except (TypeError, ValueError):
        n = DEFAULT_DOWNLOAD_WORKERS
    return max(1, min(MAX_DOWNLOAD_WORKERS, n))


def _sync_plan(job: dict) -> dict | None:
    """vault.sync_plan() for a sync job. Reading the playlist can fail (offline,
    private): the sync then runs without a plan, it never fails because of it."""
    try:
        return vault.sync_plan(job["output_dir"], job.get("multi_urls") or [job["url"]], job["opts"])
    except Exception as exc:
        log.warning(f"sync plan for {job['output_dir']} failed: {exc}")
        return None


def _is_item(listed: dict, item: dict) -> bool:
    """Whether an item of a job's list is the one yt-dlp is at, both as the playlist gave them. By its
    link: the list may have changed since, and two items may share an id (the end of their links). One
    whose link has changed (a signed address) or that has none by its id."""
    if item.get("url") and listed["url"] == item["url"]:
        return True
    return bool(item.get("id")) and listed["id"] == item["id"] and (
        not item.get("url") or listed["idx"] == item.get("idx"))


class FolderBusyError(Exception):
    """A folder that a job and a move both want, in words for the user (the server answers 409)."""


class JobManager:
    def __init__(self) -> None:
        self._cv = threading.Condition()
        # Folders being moved (folder_move): nothing may be queued into them until the move ends
        self._moving: list[str] = []
        # One save at a time, the newest snapshot last: two threads saving
        # could write an older one last (a cancelled job offered again at the
        # next start). Taken only after the snapshot is made, never while
        # waiting for _cv: a worker saves with _cv held, so the other order
        # deadlocks (a download added while another one finished)
        self._persist_lock = threading.Lock()
        self._persist_seq = 0       # snapshots taken (under _cv)
        self._saved_seq = 0         # newest snapshot written (under _persist_lock)
        self._pending: list[dict] = []   # waiting, in run order (reorderable)
        self._jobs: list[dict] = []      # everything: pending + active + finished
        self._active_count = 0
        self._push: Callable[[dict], None] = lambda event: None
        self._on_idle: Callable[[list[dict]], None] = lambda done: None
        self._on_change: Callable[[], None] = lambda: None
        # Jobs that saved something since the queue was last idle
        self._done_since_idle: list[dict] = []
        self._started = False
        self.restorable: list[dict] = []
        self._load_restorable()

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self, push_fn: Callable[[dict], None],
              on_idle: Callable[[list[dict]], None] | None = None,
              on_change: Callable[[], None] | None = None) -> None:
        """Attach the SSE broadcast function and spawn the worker pool.

        on_idle(done) runs (on its own thread) each time the queue runs dry,
        with the jobs that downloaded something since it last did.
        """
        self._push = push_fn
        if on_idle is not None:
            self._on_idle = on_idle
        if on_change is not None:
            # Every change of the queue (the desktop shell's tray: a download for
            # later emits no progress event)
            self._on_change = on_change
        if self._started:
            return
        self._started = True
        for i in range(MAX_DOWNLOAD_WORKERS):
            threading.Thread(target=self._worker, name=f"dl-worker-{i}", daemon=True).start()

    # ── Enqueue / cancel / reorder ─────────────────────────────────────────────

    def enqueue(self, url: str, output_dir: str, opts: dict,
                library_id: str | None = None,
                job_type: str = "feed",
                label: str = "",
                multi_urls: list | None = None,
                sync_path: str | None = None,
                not_before: float | None = None,
                folder_there: bool = False,
                items: list[dict] | None = None,
                playlist: dict | None = None) -> dict:
        """Queue a job. not_before (epoch seconds) holds it until that time.
        folder_there: a resumed sync's folder was there before.
        items: what a Feed playlist will download, for a window opened later (playlists());
        playlist: what a resumed job had left of it."""
        if items:
            playlist = {"items": items[:PLAYLIST_ITEMS_KEEP], "total": len(items), "done": 0}
        job: dict = {
            "id": str(uuid.uuid4()),
            "type": job_type,
            "label": label or url,
            "url": url,
            "multi_urls": multi_urls,
            "output_dir": output_dir,
            "opts": opts,
            "library_id": library_id,
            "sync_path": sync_path,
            "not_before": not_before,
            # A sync's folder that goes away while it waits isn't made again (run_job); one
            # that isn't there when somebody asks for the sync is
            "folder_there": job_type == "sync" and (folder_there or os.path.isdir(output_dir)),
            # {items: still to come, total, done}, never changed in place (_persist writes it
            # outside the lock); None once the job ends
            "playlist": playlist,
            "status": "queued",
            "cancel_event": threading.Event(),
            "counts": {"new": 0, "errors": 0},
        }
        from .folder_move import is_inside
        with self._cv:
            if any(is_inside(p, m) for m in self._moving for p in (output_dir, sync_path) if p):
                raise FolderBusyError("This folder is being moved. Queue it again once the move is done.")
            self._jobs.append(job)
            self._pending.append(job)
            self._cv.notify_all()
        self._persist()
        return job

    def cancel(self, job_id: str) -> dict | None:
        """Cancel a queued or active job. Returns the job, or None if unknown."""
        with self._cv:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
            if job is None:
                return None
            job["cancel_event"].set()
            never_ran = job["status"] == "queued"
            if never_ran:
                job["status"] = "cancelled"
                if job in self._pending:
                    self._pending.remove(job)
        self._persist()
        if never_ran:
            # Its one terminal event (a running job's comes from its run): a
            # Feed list waiting on a LATER job let go of it only on a restart.
            # Quiet: the Queue's own "Removed" says it
            self._make_cb(job)({"status": "cancelled", "quiet": True})
        return job

    def drop_waiting_auto_syncs(self, still_scheduled: Callable[[str], bool]) -> list[str]:
        """Cancel the auto-syncs still waiting in the queue whose folder no longer
        auto-syncs (auto-sync turned off, the folder's schedule set to off): the
        scheduler queued them for a setting the user just took back. One already
        running goes on (its CANCEL stops it); syncs the user started stay."""
        with self._cv:
            waiting = [j for j in self._pending
                       if j.get("type") == "sync" and (j.get("opts") or {}).get("auto_sync")
                       and j["status"] == "queued" and not still_scheduled(j.get("sync_path") or "")]
        dropped = [j["id"] for j in waiting if self.cancel(j["id"])]
        if dropped:
            log.info(f"auto-sync turned off: {len(dropped)} waiting sync(s) taken out of the queue")
        return dropped

    def skip(self, job_id: str, items: list[str]) -> dict | None:
        """Leave items out of a queued or running job: playlist entries by id
        or link, links of a multi-link job. One already downloading finishes.
        Returns the job, or None when it is unknown or already over."""
        items = [str(i) for i in items if i]
        with self._cv:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
            if job is None or job["status"] not in ("queued", "active"):
                return None
            removed = job["opts"].setdefault("skip_items", [])
            removed.extend(i for i in items if i not in removed)
            self._not_waiting(job, lambda i: i["id"] in items or i["url"] in items)
        self._persist()
        return job

    # ── What a Feed playlist still has to download ─────────────────────────────

    def _not_waiting(self, job: dict, over: Callable[[dict], bool], done: bool = False) -> bool:
        """Take the items `over` names out of the job's list. Whether anything changed. done: one is
        downloaded; a resumed run says so again of those it finds there, which aren't in it any more."""
        with self._cv:
            playlist = job.get("playlist")
            if not playlist:
                return False
            items = [i for i in playlist["items"] if not over(i)]
            past_the_end = done and not items and playlist["total"] > PLAYLIST_ITEMS_KEEP
            if len(items) == len(playlist["items"]) and not past_the_end:
                return False
            job["playlist"] = {**playlist, "items": items, "done": playlist["done"] + done}
            return True

    def playlists(self) -> list[dict]:
        """The `playlist_plan` of each running Feed playlist as it is now, for a page that opens."""
        with self._cv:
            return [{"status": "playlist_plan", **j["playlist"], "job_id": j["id"], "job_type": j["type"],
                     "job_label": j["label"], "at": time.time()}
                    for j in self._jobs if j["status"] == "active" and j.get("playlist")]

    def retry(self, job_id: str, url: str | None = None) -> dict | None:
        """Run job `job_id` again, or just `url` from it, with its options and folder.

        A plain re-download used the Feed defaults, so an item of an MP3
        playlist came back as video. One item is a plain download (no sync
        time or sync log); the whole job is re-run as what it was, a sync
        included. A `url` that is the job's own is the job, not an item of
        it: its only link (or the folder a sync of several playlists is named
        by, which its `error` carries) is the whole job again, one link of a
        sync of several playlists is a sync of that playlist into the folder.
        None when the job is no longer known.
        """
        with self._cv:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
        if job is None:
            return None
        links = job.get("multi_urls") or [job["url"]]
        if url == job["url"] and url not in links:
            url = None  # a sync of several playlists is named by its folder
        if url and url not in links:
            # One video, whatever the job was: no choice of items, and its error is the job's
            opts = {**job["opts"], "is_playlist": False, "playlist_items": "", "picked": []}
            return self._retried(job, url, self.enqueue(url, job["output_dir"], opts, job.get("library_id"),
                                job_type="feed", label=f"Retry — {url}"))
        if url and len(links) > 1:
            sync = job["type"] == "sync"
            return self._retried(job, url, self.enqueue(url, job["output_dir"], dict(job["opts"]), job.get("library_id"),
                                job_type=job["type"], label=job["label"] if sync else f"Retry — {url}",
                                sync_path=job.get("sync_path")))
        return self._retried(job, None, self.enqueue(
            job["url"], job["output_dir"], dict(job["opts"]), job.get("library_id"), job_type=job["type"],
            label=job["label"], multi_urls=job.get("multi_urls"), sync_path=job.get("sync_path")))

    def _retried(self, old: dict, url: str | None, new: dict) -> dict:
        """`old` (or its item `url`) runs again as `new`: it isn't a failure to show, or to retry, any
        more. It stayed in FAILED after the retry had saved it, next to a RETRY that saved it twice."""
        if url is None:
            old["retried"] = True      # its row in the job list is the new job's now (status())
        self._push({"status": "retried", "job_id": old["id"], "url": url})
        return new

    def start_now(self, job_id: str) -> bool:
        """Drop a queued job's scheduled start time. False if it isn't queued."""
        with self._cv:
            job = next((j for j in self._pending if j["id"] == job_id), None)
            if job is None:
                return False
            job["not_before"] = None
            self._cv.notify_all()
        self._persist()
        return True

    def _next_runnable(self) -> int | None:
        """Index in the pending order of the first job due to run (lock held)."""
        now = time.time()
        return next((i for i, j in enumerate(self._pending)
                     if not j.get("not_before") or j["not_before"] <= now), None)

    def _seconds_to_next_due(self) -> float:
        """How long a worker may sleep (lock held): until the earliest scheduled
        job is due, at most WORKER_POLL_SECS (config changes, missed wakeups)."""
        now = time.time()
        due = [j["not_before"] - now for j in self._pending if j.get("not_before")]
        return max(0.05, min([WORKER_POLL_SECS, *due]))

    def has_sync_for(self, sync_path: str) -> bool:
        """True when a sync for this folder is already queued or running."""
        with self._cv:
            return any(
                j.get("sync_path") == sync_path and j["status"] in ("queued", "active")
                for j in self._jobs
            )

    def same_sync(self, sync_path: str, urls: list[str], opts: dict) -> dict | None:
        """The sync of this folder that is queued or running with these very playlists and
        options, if there is one: another would only do the same again, at the same time."""
        with self._cv:
            return next((j for j in self._jobs
                         if j.get("sync_path") == sync_path and j["status"] in ("queued", "active")
                         and not j["cancel_event"].is_set()   # it is ending: this is a new wish
                         and j.get("multi_urls") == urls
                         and all(j["opts"].get(k) == v for k, v in opts.items())), None)

    def fetching_again(self, url: str, folder: str) -> dict | None:
        """The job that already fetches this item again into `folder`, queued or running."""
        with self._cv:
            return next((j for j in self._jobs
                         if j["opts"].get("fetch_again") and j["url"] == url and j["output_dir"] == folder
                         and j["status"] in ("queued", "active") and not j["cancel_event"].is_set()), None)

    def uses_folder(self, folder: str) -> bool:
        """True when a queued or running job downloads into `folder` (or a
        folder inside it): it can't be moved from under the job."""
        from .folder_move import is_inside
        with self._cv:
            return any(
                j["status"] in ("queued", "active")
                and any(is_inside(p, folder) for p in (j.get("output_dir"), j.get("sync_path")) if p)
                for j in self._jobs
            )

    @contextlib.contextmanager
    def moving(self, folder: str):
        """Hold `folder` for a move: refused (FolderBusyError) while a job uses it, and no job can be
        queued into it until the block ends. Across drives a move copies, then deletes the
        original: a sync queued meanwhile saved files the copy had already passed, deleted with it."""
        with self._cv:
            if self.uses_folder(folder):
                raise FolderBusyError("A download into this folder is queued or running. Move it once that is done.")
            self._moving.append(folder)
        try:
            yield
        finally:
            with self._cv:
                self._moving.remove(folder)

    def has_active(self) -> bool:
        with self._cv:
            return self._active_count > 0

    def cancel_active(self) -> list[str]:
        """Cancel every running job (legacy /api/cancel semantics)."""
        with self._cv:
            active = [j for j in self._jobs if j["status"] == "active"]
            for j in active:
                j["cancel_event"].set()
        return [j["id"] for j in active]

    def reorder(self, job_id: str, new_index: int) -> bool:
        """Move a queued job to a new position in the pending order."""
        with self._cv:
            job = next((j for j in self._pending if j["id"] == job_id), None)
            if job is None:
                return False
            self._pending.remove(job)
            self._pending.insert(max(0, min(new_index, len(self._pending))), job)
        self._persist()
        return True

    # ── Status ─────────────────────────────────────────────────────────────────

    def status(self) -> dict:
        with self._cv:
            pending_order = {j["id"]: i for i, j in enumerate(self._pending)}
            jobs = []
            for j in self._jobs:
                if j.get("retried") and j["status"] in TERMINAL_STATUSES:
                    continue
                pub = {k: v for k, v in j.items() if k not in PUBLIC_SKIP_KEYS}
                if j["id"] in pending_order:
                    pub["queue_position"] = pending_order[j["id"]]
                jobs.append(pub)
        return {
            "jobs": jobs,
            "queued": sum(1 for j in jobs if j["status"] == "queued"),
            "active": sum(1 for j in jobs if j["status"] == "active"),
            "workers": configured_workers(),
        }

    # ── Restart persistence ────────────────────────────────────────────────────

    def _persist(self) -> None:
        """Save every unfinished job: running ones first, then the queue.

        A download still running when the app closes is the one most worth
        offering again (yt-dlp resumes its .part file); saving only the
        queued jobs lost it.
        """
        with self._cv:
            unfinished = [j for j in self._jobs if j["status"] == "active"] + self._pending
            # And those of the last run, until somebody resumes or discards them: a download (or
            # auto-sync) that ran before the prompt was answered erased them
            pending = [{k: j.get(k) for k in _PERSIST_KEYS} for j in self.restorable + unfinished]
            self._persist_seq += 1
            seq = self._persist_seq
        try:
            with self._persist_lock:
                if seq < self._saved_seq:
                    return              # a newer snapshot is already on disk
                self._saved_seq = seq
                # A queued job is one the computer should stay awake for, a
                # scheduled one included (it can't start in a sleeping computer)
                power.keeper.set(bool(unfinished) and bool(load_config().get("keep_awake", True)))
                if pending:
                    # Whole or not at all: a torn file lost every saved job
                    write_atomic(QUEUE_STATE_PATH, json.dumps(pending).encode("utf-8"))
                elif QUEUE_STATE_PATH.exists():
                    QUEUE_STATE_PATH.unlink()
        except OSError as exc:
            log.warning(f"queue persist failed: {exc}")
        try:
            self._on_change()
        except Exception as exc:
            log.warning(f"queue change not reported: {exc}")

    def _load_restorable(self) -> None:
        try:
            if QUEUE_STATE_PATH.exists():
                data = json.loads(QUEUE_STATE_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.restorable = [j for j in data if isinstance(j, dict) and j.get("url")]
        except Exception as exc:
            log.warning(f"could not read persisted queue: {exc}")

    def restore_pending(self) -> list[str]:
        """Re-enqueue jobs that were unfinished when the app last exited."""
        restored = []
        for j in self.restorable:
            if j.get("type") == "sync" and j.get("sync_path") and self.has_sync_for(j["sync_path"]):
                # Auto-sync queued this folder again while the prompt waited (a sync left
                # unfinished is still due): a second run would only read its playlists again
                log.info(f"not resumed: a sync of {j['sync_path']} is already queued")
                continue
            job = self.enqueue(
                j["url"], j.get("output_dir") or download_root(load_config()),
                {**(j.get("opts") or {}), "resumed": True}, j.get("library_id"),
                job_type=j.get("type", "feed"), label=j.get("label", ""),
                multi_urls=j.get("multi_urls"), sync_path=j.get("sync_path"),
                not_before=j.get("not_before"),  # a scheduled job keeps its time
                # Once started, it made its folder
                folder_there=bool(j.get("folder_there") or (j.get("opts") or {}).get("started_at")),
                playlist=j.get("playlist"))
            restored.append(job["id"])
        self.restorable = []
        self._persist()   # they are in the queue's own list now, once
        return restored

    def discard_restorable(self) -> None:
        self.restorable = []
        self._persist()   # what is queued now stays saved

    # ── Worker pool ────────────────────────────────────────────────────────────

    def _worker(self) -> None:
        while True:
            with self._cv:
                # Scheduled jobs wait for their time: wake when the next one is due
                while self._active_count >= configured_workers() or self._next_runnable() is None:
                    self._cv.wait(timeout=self._seconds_to_next_due())
                job = self._pending.pop(self._next_runnable())
                if job["cancel_event"].is_set() or job["status"] == "cancelled":
                    job["status"] = "cancelled"
                    self._cv.notify_all()
                    continue
                job["status"] = "active"
                job["_t0"] = time.monotonic()
                # Kept through a restart: a resumed job knows its own files (downloader.own_files_since)
                job["opts"].setdefault("started_at", time.time())
                if self._active_count == 0:
                    # Pause is one flag shared by every running download; a
                    # pause left over from an idle queue must not freeze this job
                    downloader.resume()
                self._active_count += 1
            self._persist()
            try:
                try:
                    status = self.run_job(job)
                except Exception as exc:
                    status = "failed"
                    job["error"] = str(exc)
                    # The UI is waiting on a terminal event for this job
                    self._make_cb(job)(
                        {"status": "error", "message": str(exc), "url": job.get("url")})
                with self._cv:
                    job["status"] = status
                    if status == "complete" and job["counts"]["new"]:
                        self._done_since_idle.append(job)
                self._on_finished(job, status)
            except Exception as exc:
                log.warning(f"post-job bookkeeping failed: {exc}")
            finally:
                with self._cv:
                    self._active_count -= 1
                    if self._active_count == 0:
                        downloader.resume()
                    self._trim_finished()
                    # Saved before waking waiters, so an idle queue is also
                    # an up-to-date file (the lock is re-entrant)
                    self._persist()
                    done: list[dict] = []
                    if self._active_count == 0 and self._next_runnable() is None:
                        done, self._done_since_idle = self._done_since_idle, []
                    self._cv.notify_all()
                if done:
                    threading.Thread(target=self._report_idle, args=(done,), daemon=True).start()

    def _report_idle(self, done: list[dict]) -> None:
        try:
            self._on_idle(done)
        except Exception as exc:
            log.warning(f"queue-finished action failed: {exc}")

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Block until nothing is running or due to run (scheduled jobs don't
        count). False on timeout."""
        with self._cv:
            return self._cv.wait_for(
                lambda: self._next_runnable() is None and self._active_count == 0, timeout)

    def _trim_finished(self) -> None:
        done = [j for j in self._jobs if j["status"] in TERMINAL_STATUSES]
        if len(done) > JOB_HISTORY_KEEP:
            for old in done[:-JOB_HISTORY_KEEP]:
                if old in self._jobs:
                    self._jobs.remove(old)

    # ── Job execution ──────────────────────────────────────────────────────────

    def run_job(self, job: dict) -> str:
        """Run all URLs of a job and emit its one terminal event.

        Returns the aggregate status. Every downloader run ends in its own
        terminal event; with several URLs (a folder linked to more than one
        playlist) passing those through told the UI "failed" mid-job, or
        showed an error for a job that then counted as complete. They are held
        back here and summed up into exactly one.
        """
        urls = job.get("multi_urls") or [job["url"]]
        cancel_event = job.setdefault("cancel_event", threading.Event())
        job.setdefault("counts", {"new": 0, "errors": 0})
        # The metadata toggle is read at run time so config changes apply to
        # already-queued jobs too.
        job["opts"]["write_metadata"] = load_config().get("write_metadata", True)
        if job["type"] == "sync":
            # Its links are lists whatever they look like (/sets/…, a channel)
            job["opts"]["is_playlist"] = True
        # Items ✕'d in the Queue (ids or links); skip() adds to this very list
        removed = job["opts"].setdefault("skip_items", [])
        push = self._make_cb(job)
        if job.get("folder_there") and not os.path.isdir(job["output_dir"]):
            log.warning(f"not synced: {job['output_dir']} isn't there any more (its drive unplugged?)")
            job["stopped"] = {"status": "error", "message": downloader.FOLDER_GONE, "url": job["url"],
                              "library_id": job.get("library_id")}
            return self._emit_terminal(job, [], push)
        if job["type"] == "sync":
            # What the sync will download and what the folder already has,
            # before the first download starts (the Queue lists it)
            plan = _sync_plan(job)
            if plan:
                push({"status": "sync_plan", **plan})
        if job.get("playlist"):
            # For a page that doesn't have the list: opened since, or the job is resumed
            push({"status": "playlist_plan", **job["playlist"]})
        opts = job["opts"]
        if opts.get("picked"):
            try:
                positions, gone = downloader.find_picked(job["url"], opts["picked"], opts, cancel_event)
            except downloader.AnalysisStoppedError:
                return self._emit_terminal(job, [], push)
            for item in gone:
                self._not_waiting(job, lambda i, item=item: _is_item(i, item))
                push({"status": "item_failed", "reason": "error", "url": item["url"] or None,
                      "message": f"{item['title'] or item['url'] or item['id']}: no longer in the list"})
            if not positions:
                job["error"] = "None of the chosen items is in the list any more."
                push({"status": "error", "message": job["error"], "url": job["url"]})
                return "failed"
            opts = {**opts, "playlist_items": positions}    # skip_items stays the job's own list
        # (url, result, terminal event, whether the run already reported item_failed)
        outcomes: list[tuple[str, str, dict, bool]] = []
        for url in urls:
            if cancel_event.is_set() or (outcomes and downloader.connection_lost(outcomes[-1][2])):
                break
            if url in removed:
                push({"status": "item_skipped", "reason": "removed", "title": url})
                continue
            terminal: dict = {}
            reported: list[bool] = []

            def _cb(event: dict, terminal: dict = terminal, reported: list = reported, url: str = url) -> None:
                if event.get("status") in TERMINAL_EVENTS:
                    terminal.update(event)
                    return
                if event.get("status") == "item_failed":
                    reported.append(True)
                if event.get("status") == "item_done" and len(urls) > 1 and event.get("playlist_index") is None:
                    self._not_waiting(job, lambda i: i["url"] == url, done=True)   # the link itself, one of several
                push(event)

            result = downloader.download_video(
                url, job["output_dir"], opts, _cb,
                job.get("library_id"), cancel_event=cancel_event,
                pause_event=downloader._pause_event)
            outcomes.append((url, result, terminal, bool(reported)))
            if len(urls) > 1 and result != "cancelled" and self._not_waiting(job, lambda i, url=url: i["url"] == url):
                self._persist()
            if result == "error" and downloader.stops_the_run(terminal.get("message"), job["output_dir"]):
                # The drive is full or gone: every link after this one would fail the same way
                job["stopped"] = terminal
                break
        return self._emit_terminal(job, outcomes, push)

    def _emit_terminal(self, job: dict, outcomes: list[tuple[str, str, dict, bool]],
                       push: Callable[[dict], None]) -> str:
        if job["cancel_event"].is_set() or any(r == "cancelled" for _, r, _, _ in outcomes):
            push({"status": "cancelled"})
            return "cancelled"
        failed = [(url, t, reported) for url, r, t, reported in outcomes if r == "error"]
        job["stopped"] = job.get("stopped") or next((t for _, t, _ in failed if downloader.connection_lost(t)), None)
        if job.get("stopped"):
            # Stopped part-way (the drive is full or gone): an error whatever the links before
            # it saved, so a sync isn't stamped as done and tries again (scheduler.hold_off)
            terminal = job["stopped"]
            job["error"] = terminal.get("message") or "Download failed"
            push(terminal)
            return "failed"
        if outcomes and len(failed) == len(outcomes):
            url, terminal, _ = failed[-1]
            job["error"] = terminal.get("message") or "Download failed"
            push(terminal or {"status": "error", "message": job["error"], "url": url})
            return "failed"
        done = next((t for _, r, t, _ in reversed(outcomes) if r != "error" and t), None)
        complete = dict(done) if done else {"status": "complete", "title": job.get("label") or job["url"]}
        if failed:
            for url, terminal, reported in failed:
                if reported:
                    continue  # its items were already listed as failed
                push({"status": "item_failed", "reason": "error", "url": url,
                      "code": terminal.get("code"),
                      "message": terminal.get("message") or f"Could not download {url}"})
            note = f"{len(failed)} of {len(outcomes)} links could not be downloaded."
            complete["warning"] = " ".join(w for w in (complete.get("warning"), note) if w)
        if job["type"] == "sync":
            complete["sync_summary"] = {"new": job["counts"]["new"],
                                        "already": job["report"]["archived"],
                                        "failed": job["counts"]["errors"]}
            if job["opts"].get("auto_sync"):
                complete["auto"] = True      # the scheduler started it (the tray says so)
            if job["opts"].get("mirror_not_applied"):
                # A MIRROR folder synced without its preview: only added
                complete["sync_summary"]["mirror_not_applied"] = True
        push(complete)
        return "complete"

    def _make_cb(self, job: dict) -> Callable[[dict], None]:
        report = job.setdefault("report", _empty_report())

        def _cb(event: dict) -> None:
            status = event.get("status")
            if status == "item_over":
                if self._not_waiting(job, lambda i: _is_item(i, event["item"]), event["done"]):
                    self._persist()     # not waiting after a restart either
                return
            if status in TERMINAL_EVENTS:
                with self._cv:
                    job["playlist"] = None
            if status == "item_skipped":
                # For the sync report only; one per archived item is no UI news
                if event.get("reason") == "filtered":
                    _keep(report["filtered"], event.get("title") or "?")
                elif event.get("reason") == "removed":
                    _keep(report["filtered"], f"{event.get('title') or '?'} (removed from the queue)")
                else:
                    report["archived"] += 1
                return
            if status == "item_done":
                job["counts"]["new"] += 1
                _keep(report["added"], event.get("title") or "?")
            elif status == "item_failed":
                job["counts"]["errors"] += 1
            # Tag so the frontend can attribute events with concurrent workers
            event.setdefault("job_id", job["id"])
            event.setdefault("job_type", job["type"])
            event.setdefault("job_label", job["label"])
            # Where it's saving: the status bar's OUT follows a download sent elsewhere (SAVE TO, a vault sync)
            folder = job.get("sync_path") or job.get("output_dir")
            if folder:
                event.setdefault("job_folder", folder)
            # Plain-language title/hint/action next to yt-dlp's raw message
            errors.annotate(event)
            if status == "item_failed":
                _keep(report["failed"], {"item": event.get("item"), "message": event.get("message"), "url": event.get("url"),
                                         "title": event.get("title"), "hint": event.get("hint")})
            self._push(event)
        return _cb

    def _on_finished(self, job: dict, status: str) -> None:
        """Post-job bookkeeping for syncs: the folder's sync report (whatever
        the outcome), and on success the sync timestamps and sync_log row."""
        if job.get("type") != "sync":
            return
        duration = int(time.monotonic() - job.get("_t0", time.monotonic()))
        report = job.get("report") or _empty_report()
        folder = job.get("sync_path") or job.get("output_dir")
        if folder:
            try:
                analytics.record_sync_report(folder, status, report, duration,
                                             error=job.get("error"))
            except Exception as exc:
                log.warning(f"sync report not saved: {exc}")
            if status != "cancelled":
                vault.clean_stale_parts(folder, STALE_PART_DAYS * 86400)
        if status != "complete":
            return
        # Stamped on completion, not enqueue, so a failed sync isn't "synced"
        # Local time with its UTC offset: one moment wherever the computer is later. A
        # bare local time (MellowDLP <= 2.17, still read) shifted with a trip across
        # time zones: back from Kiribati to Samoa, a day's sync was skipped
        t_done = datetime.now().astimezone().isoformat(timespec="seconds")
        sync_path = job.get("sync_path")
        if sync_path:
            def _stamp(cfg: dict) -> None:
                cfg.setdefault("vault_sync_times", {})[sync_path] = t_done
            update_config(_stamp)
            # One left unfinished by the last run and not resumed yet is done with this
            self.restorable = [j for j in self.restorable
                               if j.get("type") != "sync" or j.get("sync_path") != sync_path]
        if folder:
            playlist_file.refresh(folder)   # its saved .m3u8, if it has one
        if job.get("library_id"):
            analytics.update_library_last_synced(job["library_id"])
        counts = job.get("counts", {})
        analytics.record_sync_log(
            job.get("library_id") or "", counts.get("new", 0),
            report["archived"] + len(report["filtered"]), counts.get("errors", 0), duration)


def _empty_report() -> dict:
    """What a sync did, item by item (see analytics.record_sync_report)."""
    return {"added": [], "failed": [], "filtered": [], "archived": 0}


def _keep(items: list, item) -> None:
    """Append to a report list, up to SYNC_REPORT_ITEMS_KEEP entries."""
    if len(items) < SYNC_REPORT_ITEMS_KEEP:
        items.append(item)


manager = JobManager()
