"""#131: the daily sync through what real life does to it, on a fake clock.

The scheduler (scheduler.tick at the clock's time), the real job queue and the
sync's bookkeeping (stamp, report, card) run as in the app; only the clock and
the downloader are stand-ins (`Site`: what the playlists hold, whether the
network is up, when the drive fills). Each test also checks what the user sees:
the sync's `complete` / `error` event (its toast), the vault card's trouble
line and the sync report. The real downloader against a local site:
tests/browser/test_daily_sync_real.py. What each case looks like: docs/DAILY_SYNC.md.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mellow import analytics, jobs, scheduler, server, vault
from mellow.config import load_config, update_config
from mellow.constants import (
    SCHEDULER_CLOCK_JUMP_SECS,
    SCHEDULER_TICK_SECS,
    SCHEDULER_WAKE_CHECK_SECS,
    SCHEDULER_WAKE_GRACE_SECS,
    SYNC_RETRY_BACKOFF_SECS,
    SYNC_STAMP_FUTURE_SLACK_SECS,
)

PL = "https://videos.example/playlist?list=chill"
PL2 = "https://videos.example/playlist?list=jazz"
NETWORK_DOWN = ("ERROR: [generic] Unable to download webpage: <urlopen error [Errno -3] "
                "Temporary failure in name resolution> (caused by URLError)")
DISK_FULL = "ERROR: unable to write data: [Errno 28] No space left on device"
PRIVATE = "ERROR: [youtube:tab] jazz: This playlist is private"
H = 3600

needs_tzset = pytest.mark.skipif(not hasattr(time, "tzset"), reason="changing the time zone needs time.tzset (POSIX)")


def at(text: str) -> float:
    """Local 'YYYY-MM-DD HH:MM' as epoch seconds."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


class Clock:
    def __init__(self, text: str) -> None:
        self.now = at(text)

    def set(self, text: str) -> None:
        self.now = at(text)

    def advance(self, secs: float) -> None:
        self.now += secs

    def day(self) -> str:
        return datetime.fromtimestamp(self.now).strftime("%Y-%m-%d")


class Site:
    """The stand-in downloader: what the playlists hold and how the world is.

    It behaves as downloader.download_video does for a sync: an archive per
    folder (an item downloaded once is skipped after), item_failed for an item
    that fails, `error` when nothing could be read, and at a full drive it
    stops at that item (downloader._RunStopped)."""

    def __init__(self) -> None:
        self.playlists = {PL: ["a", "b", "c"], PL2: ["x", "y"]}
        self.archive: set[tuple[str, str]] = set()
        self.saved: list[tuple[str, str]] = []     # every file written, in order
        self.runs: list[str] = []                   # links the downloader was given
        self.down = False                           # no network at all
        self.drop_after: int | None = None          # the network drops after this many items
        self.full_after: int | None = None          # the drive fills after this many items
        self.private: set[str] = set()
        self.gate: threading.Event | None = None    # hold every run until set

    def download(self, url, out, opts, cb, library_id=None, cancel_event=None, pause_event=None):
        self.runs.append(url)
        if self.gate is not None:
            self.gate.wait(10)
        if self.down or url in self.private:
            cb({"status": "error", "message": NETWORK_DOWN if self.down else PRIVATE, "url": url})
            return "error"
        done = 0
        for vid in self.playlists[url]:
            if (out, vid) in self.archive:
                cb({"status": "item_skipped", "reason": "archive"})
                continue
            if self.full_after is not None and done >= self.full_after:
                cb({"status": "item_failed", "reason": "error", "message": DISK_FULL})
                cb({"status": "error", "message": DISK_FULL, "url": url})
                return "error"
            if self.drop_after is not None and done >= self.drop_after:
                cb({"status": "item_failed", "reason": "error", "message": f"ERROR: [generic] {vid}: {NETWORK_DOWN[7:]}"})
                continue
            self.archive.add((out, vid))
            self.saved.append((out, vid))
            done += 1
            cb({"status": "item_done", "title": vid})
        cb({"status": "complete", "title": url})
        return "success"


class Life:
    """MellowDLP running on the fake clock."""

    def __init__(self, clock: Clock, site: Site, folder: str, events: list, reports: list) -> None:
        self.clock, self.site, self.folder, self.events, self.reports = clock, site, folder, events, reports

    def tick(self) -> list[str]:
        """One scheduler tick at the clock's time; the syncs it queued run to their end."""
        queued = scheduler.tick(server._auto_sync, jobs.manager.has_sync_for, now=self.clock.now)
        assert jobs.manager.wait_idle(10)
        return queued

    def live(self, until: str, step: float = SCHEDULER_TICK_SECS) -> list[tuple[str, str]]:
        """Tick every `step` until that time: (day, folder) of every sync queued."""
        synced = []
        end = at(until)
        while self.clock.now < end:
            synced += [(self.clock.day(), folder) for folder in self.tick()]
            self.clock.advance(step)
        return synced

    def terminals(self) -> list[dict]:
        return [e for e in self.events if e.get("status") in jobs.TERMINAL_EVENTS and e.get("job_type") == "sync"]

    def card(self, folder: str | None = None) -> dict:
        """The vault card's trouble line (sync_failures / sync_retry_in)."""
        card = {"path": folder or self.folder}
        vault._add_sync_trouble(card, load_config(), analytics.recent_sync_outcomes(card["path"]))
        return card

    def stamp(self, folder: str | None = None) -> str | None:
        return load_config().get("vault_sync_times", {}).get(folder or self.folder)


@pytest.fixture
def life(client, tmp_path, monkeypatch):
    folder = tmp_path / "music" / "Chill"
    folder.mkdir(parents=True)
    update_config(lambda c: c.update(
        auto_sync_enabled=True, auto_sync_default_interval="daily", auto_sync_time="03:00",
        download_workers=1, vault_playlists={str(folder): [PL]}, vault_sync_times={}))
    scheduler._last_attempt.clear()
    clock = Clock("2026-12-01 12:00")
    site = Site()
    events: list[dict] = []
    reports: list[tuple[str, str, float]] = []

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(clock.now, tz)

    # The sync's stamp (jobs._on_finished) and its report's age on the fake clock
    monkeypatch.setattr(jobs, "datetime", FakeDatetime)
    real_record = analytics.record_sync_report

    def record(folder, status, *args, **kwargs):
        reports.append((folder, status, clock.now))
        real_record(folder, status, *args, **kwargs)

    def outcomes_of(folders):
        return {f: [(s, clock.now - t) for ff, s, t in reversed(reports) if ff == f]
                for f in folders if any(ff == f for ff, _, _ in reports)}

    monkeypatch.setattr(analytics, "record_sync_report", record)
    monkeypatch.setattr(analytics, "recent_sync_outcomes_of", outcomes_of)
    monkeypatch.setattr("mellow.downloader.download_video", site.download)
    monkeypatch.setattr(jobs.manager, "_push", events.append)
    yield Life(clock, site, str(folder), events, reports)
    if site.gate is not None:
        site.gate.set()
    jobs.manager.wait_idle(10)


# ── An ordinary week ───────────────────────────────────────────────────────────

def test_it_syncs_once_a_day_at_its_time(life):
    life.clock.set("2026-12-01 03:30")
    life.tick()                                  # never synced: at once
    synced = life.live("2026-12-05 12:00")
    assert synced == [(d, life.folder) for d in ("2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05")]
    assert len(life.site.saved) == 3             # the playlist's three videos, once
    done = life.terminals()[-1]
    assert done["status"] == "complete" and done["auto"] is True
    assert done["sync_summary"] == {"new": 0, "already": 3, "failed": 0}


# ── The computer sleeps through the time ──────────────────────────────────────

def test_a_computer_asleep_at_the_time_syncs_once_when_it_wakes(life):
    life.clock.set("2026-12-01 20:00")
    life.tick()
    assert life.live("2026-12-02 02:50") == []
    # Asleep from 02:50 to 08:10: the loop's step comes back long after it should
    naps = []

    def sleep(secs):
        naps.append(secs)
        life.clock.advance(secs + (5 * H + 20 * 60 if len(naps) == 1 else 0))

    assert scheduler.sleep_until(600, sleep=sleep, clock=lambda: life.clock.now) == "woke"
    assert naps == [SCHEDULER_WAKE_CHECK_SECS, SCHEDULER_WAKE_GRACE_SECS]    # then a minute for the network
    assert life.tick() == [life.folder]
    assert life.live("2026-12-02 23:59") == []                               # not twice
    assert life.live("2026-12-03 03:10") == [("2026-12-03", life.folder)]    # back at its time


def test_the_loop_sleeps_in_steps_against_the_wall_clock():
    clock = Clock("2026-12-01 02:58")
    naps = []

    def sleep(secs):
        naps.append(secs)
        clock.advance(secs)

    assert scheduler.sleep_until(121, sleep=sleep, clock=lambda: clock.now) == "due"
    assert naps == [SCHEDULER_WAKE_CHECK_SECS] * 2 + [121 - 2 * SCHEDULER_WAKE_CHECK_SECS]
    assert clock.now == at("2026-12-01 02:58") + 121


def test_a_clock_moved_back_is_noticed_too():
    clock = Clock("2026-12-01 10:00")
    naps = []

    def sleep(secs):
        naps.append(secs)
        clock.advance(secs - (2 * H if len(naps) == 1 else 0))

    assert scheduler.sleep_until(300, sleep=sleep, clock=lambda: clock.now) == "woke"
    # A busy computer's late step is no jump
    late = Clock("2026-12-01 10:00")
    assert scheduler.sleep_until(60, sleep=lambda s: late.advance(s + SCHEDULER_CLOCK_JUMP_SECS - 1),
                                 clock=lambda: late.now) == "due"


# ── The app restarts during a sync ────────────────────────────────────────────

def _left_unfinished(folder: str) -> None:
    """The queue file as the app leaves it when it stops mid-sync (jobs._persist)."""
    jobs.QUEUE_STATE_PATH.write_text(json.dumps([{
        "id": "j1", "type": "sync", "label": "Sync — Chill (1 playlist(s))", "url": PL,
        "multi_urls": [PL], "output_dir": folder, "opts": {"auto_sync": True, "started_at": 1.0},
        "library_id": None, "sync_path": folder, "not_before": None}]), encoding="utf-8")


def _restart_with(manager: jobs.JobManager, monkeypatch) -> None:
    """The restarted app's queue (its workers not started: jobs stay queued)."""
    monkeypatch.setattr(jobs, "manager", manager)
    monkeypatch.setattr(server, "_enqueue_job", manager.enqueue)


def test_a_sync_cut_by_a_restart_is_not_run_twice(life, monkeypatch):
    life.clock.set("2026-12-02 03:01")
    _left_unfinished(life.folder)
    # The app starts again with a window: its resume prompt waits for the user, auto-sync doesn't
    restarted = jobs.JobManager()
    assert [j["sync_path"] for j in restarted.restorable] == [life.folder]
    _restart_with(restarted, monkeypatch)
    assert scheduler.tick(server._auto_sync, restarted.has_sync_for, now=life.clock.now) == [life.folder]
    # The user answers RESUME later: the folder's sync is already queued, not a second one
    assert restarted.restore_pending() == []
    assert [j["sync_path"] for j in restarted._pending] == [life.folder]


def test_a_sync_resumed_first_keeps_auto_sync_from_queuing_another(life, monkeypatch):
    life.clock.set("2026-12-02 03:01")
    _left_unfinished(life.folder)
    restarted = jobs.JobManager()
    _restart_with(restarted, monkeypatch)
    # In the background (the tray) main.py resumes it at once; or the user said RESUME first
    assert len(restarted.restore_pending()) == 1
    assert scheduler.tick(server._auto_sync, restarted.has_sync_for, now=life.clock.now) == []
    job = restarted._pending[0]
    assert job["opts"]["resumed"] is True and job["opts"]["auto_sync"] is True


# ── The network ───────────────────────────────────────────────────────────────

def test_the_network_drops_mid_sync_and_the_rest_comes_next_time(life):
    life.clock.set("2026-12-01 03:30")
    life.site.drop_after = 1
    assert life.tick() == [life.folder]
    done = life.terminals()[-1]
    # Toast: 1 new, 2 failed; the sync report lists them with a hint; it counts as synced
    assert done["status"] == "complete" and done["sync_summary"] == {"new": 1, "already": 0, "failed": 2}
    failed = [e for e in life.events if e.get("status") == "item_failed"]
    assert len(failed) == 2 and all(e["code"] == "network" for e in failed)
    report = analytics.get_sync_report(life.folder)
    assert len(report["failed"]) == 2 and report["failed"][0]["hint"]
    assert life.card() == {"path": life.folder}             # no trouble line: the sync itself ran
    # The network is back: the next day's sync gets the two, the first isn't downloaded again
    life.site.drop_after = None
    assert life.live("2026-12-02 03:10") == [("2026-12-02", life.folder)]
    assert sorted(v for _, v in life.site.saved) == ["a", "b", "c"]


def test_no_network_at_the_time_retries_after_an_hour_then_longer(life):
    life.clock.set("2026-12-01 03:01")
    life.site.down = True
    assert life.tick() == [life.folder]
    err = life.terminals()[-1]
    assert err["status"] == "error" and err["code"] == "network" and err["title"]
    assert life.stamp() is None                              # not synced
    assert life.card() == {"path": life.folder, "sync_failures": 1, "sync_retry_in": H}
    assert life.live("2026-12-01 04:00") == []               # an hour's wait
    assert life.live("2026-12-01 04:05") == [("2026-12-01", life.folder)]
    assert life.card()["sync_failures"] == 2 and H < life.card()["sync_retry_in"] <= 2 * H
    life.site.down = False
    assert life.live("2026-12-01 06:05") == [("2026-12-01", life.folder)]
    assert life.card() == {"path": life.folder} and life.stamp().startswith("2026-12-01T06:0")
    assert life.stamp()[-6] in "+-"                          # with its UTC offset
    assert len(life.site.saved) == 3


# ── The drive fills up ────────────────────────────────────────────────────────

def test_a_full_drive_stops_the_sync_reports_it_and_tries_again_later(life):
    update_config(lambda c: c["vault_playlists"].update({life.folder: [PL, PL2]}))
    life.clock.set("2026-12-01 03:01")
    life.site.full_after = 1
    assert life.tick() == [life.folder]
    assert life.site.runs == [PL]                    # stopped: the second playlist isn't started
    err = life.terminals()[-1]
    assert err["status"] == "error" and err["code"] == "disk_full"
    assert err["title"] == "The download drive is full"
    assert life.stamp() is None                      # not synced: auto-sync tries again
    assert life.card()["sync_failures"] == 1
    report = analytics.get_sync_report(life.folder)
    assert report["status"] == "failed" and report["added"] == ["a"] and "No space left" in report["error"]
    # Space freed: the next try finishes the folder; what was saved isn't downloaded again
    life.site.full_after = None
    assert life.live("2026-12-01 04:05") == [("2026-12-01", life.folder)]
    assert sorted(v for _, v in life.site.saved) == ["a", "b", "c", "x", "y"]
    assert life.terminals()[-1]["status"] == "complete"


# ── The clock changes ─────────────────────────────────────────────────────────

@pytest.fixture
def zone(monkeypatch):
    """Set the local time zone (POSIX: TZ + tzset), put back afterwards."""
    def _set(name: str) -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()
    yield _set
    monkeypatch.undo()
    time.tzset()


@needs_tzset
@pytest.mark.parametrize("daily, start, end", [
    ("03:00", "2026-03-27 12:00", "2026-03-31 12:00"),   # spring forward (Paris: 02:00 → 03:00 on the 29th)
    ("02:30", "2026-03-27 12:00", "2026-03-31 12:00"),   # a time that doesn't exist on the 29th
    ("02:30", "2026-10-23 12:00", "2026-10-27 12:00"),   # fall back: 02:30 happens twice on the 25th
    ("03:00", "2026-10-23 12:00", "2026-10-27 12:00"),
])
def test_daylight_saving_days_sync_once(life, zone, daily, start, end):
    zone("Europe/Paris")
    update_config(lambda c: c.update(auto_sync_time=daily))
    life.clock.set(start)
    life.tick()
    synced = life.live(end)
    days = [d for d, _ in synced]
    assert days == sorted(set(days)) and len(days) == 4     # one sync on each day, none twice


@needs_tzset
@pytest.mark.parametrize("trip", [("Europe/Paris", "America/New_York"), ("America/New_York", "Europe/Paris"),
                                  ("Pacific/Kiritimati", "Pacific/Pago_Pago")])
def test_travelling_across_time_zones_syncs_once_a_day_at_the_local_time(life, zone, trip):
    zone(trip[0])
    life.clock.set("2026-12-01 03:30")
    life.tick()
    assert life.live("2026-12-01 18:00") == []
    zone(trip[1])                                            # the laptop's clock follows the trip
    synced = life.live((datetime.fromtimestamp(life.clock.now) + timedelta(days=3)).strftime("%Y-%m-%d 12:00"))
    days = [d for d, _ in synced]
    # Every day once, none skipped, at 03:00 where the laptop is now (Kiribati to American Samoa
    # lives December 1st twice: it syncs on both, a day apart)
    assert len(days) >= 3 and all(
        datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d") == timedelta(days=1)
        for a, b in zip(days, days[1:]))
    last = datetime.fromtimestamp(scheduler._parse_sync_time(life.stamp()))
    assert last.strftime("%H:%M") == "03:00"


@needs_tzset
def test_a_stamp_from_before_the_utc_offset_is_still_read_as_local_time(life, zone):
    zone("Europe/Paris")
    update_config(lambda c: c.update(vault_sync_times={life.folder: "2026-12-01T03:30:00"}))
    life.clock.set("2026-12-02 02:55")
    assert life.tick() == []
    life.clock.set("2026-12-02 03:00")
    assert life.tick() == [life.folder]


def test_a_clock_set_years_ahead_then_back_doesn_t_stop_the_sync(life):
    life.clock.set("2031-06-01 03:30")                      # a wrong clock (a dead CMOS battery, a typo)
    assert life.tick() == [life.folder]
    life.clock.set("2026-12-01 12:00")                      # corrected
    assert life.tick() == [life.folder]                     # not "synced in 2031": due at once
    assert life.live("2026-12-03 03:10") == [("2026-12-02", life.folder), ("2026-12-03", life.folder)]


def test_a_clock_moved_back_doesn_t_hold_a_retry_for_that_long(life):
    life.clock.set("2026-12-05 03:01")
    life.site.down = True
    assert life.tick() == [life.folder]
    life.site.down = False
    life.clock.set("2026-12-02 12:00")                      # set three days back
    # The failure "happened" in the future: no three-day wait for its backoff
    assert life.tick() == [life.folder]
    assert life.stamp().startswith("2026-12-02T12:00")


def test_a_failure_stamped_by_a_clock_far_ahead_doesn_t_hold_the_folder():
    # Real ages (DuckDB's now()): one far ahead is long ago, one a few hours ahead (a time zone) still waits
    assert scheduler.hold_off("/f", 86400, [("failed", -(SYNC_STAMP_FUTURE_SLACK_SECS + 60))]) == (0.0, 1)
    assert scheduler.hold_off("/f", 86400, [("failed", -5 * H)]) == (SYNC_RETRY_BACKOFF_SECS, 1)


# ── Playlists and folders ─────────────────────────────────────────────────────

def test_a_playlist_gone_private_is_reported_and_the_others_still_sync(life):
    update_config(lambda c: c["vault_playlists"].update({life.folder: [PL2, PL]}))
    life.site.private.add(PL2)
    life.clock.set("2026-12-01 03:01")
    assert life.tick() == [life.folder]
    assert life.site.runs == [PL2, PL]
    done = life.terminals()[-1]
    assert done["status"] == "complete" and done["sync_summary"]["new"] == 3
    assert "1 of 2 links could not be downloaded" in done["warning"]
    failed = [e for e in life.events if e.get("status") == "item_failed"]
    assert [(e["url"], e["code"]) for e in failed] == [(PL2, "private_playlist")]
    assert analytics.get_sync_report(life.folder)["failed"][0]["url"] == PL2
    assert life.stamp() is not None                          # synced: tomorrow it's tried again
    assert life.live("2026-12-02 03:10") == [("2026-12-02", life.folder)]
    assert life.site.runs[-2:] == [PL2, PL]


def test_two_folders_due_at_the_same_minute_both_sync(life, tmp_path):
    jazz = tmp_path / "music" / "Jazz"
    jazz.mkdir()
    update_config(lambda c: c["vault_playlists"].update({str(jazz): [PL2]}))
    life.clock.set("2026-12-01 03:00")
    assert sorted(life.tick()) == sorted([life.folder, str(jazz)])
    assert sorted(v for _, v in life.site.saved) == ["a", "b", "c", "x", "y"]
    assert {e["job_folder"] for e in life.terminals() if e["status"] == "complete"} == {life.folder, str(jazz)}
    assert life.stamp() and life.stamp(str(jazz))
    assert life.live("2026-12-02 03:10") == [("2026-12-02", f) for f in (life.folder, str(jazz))]


# ── Auto-sync turned off while a sync waits ───────────────────────────────────

def _behind_a_download(life) -> dict:
    """A download holds the one worker; auto-sync's sync waits behind it."""
    life.site.gate = threading.Event()
    jobs.manager.enqueue("https://videos.example/watch?v=1", str(Path(life.folder).parent), {}, label="a download")
    deadline = time.monotonic() + 5
    while not jobs.manager.has_active() and time.monotonic() < deadline:
        time.sleep(0.01)
    life.clock.set("2026-12-01 03:01")
    assert scheduler.tick(server._auto_sync, jobs.manager.has_sync_for, now=life.clock.now) == [life.folder]
    return next(j for j in jobs.manager.status()["jobs"]
                if j.get("sync_path") == life.folder and j["status"] == "queued")


@pytest.mark.parametrize("change", [{"auto_sync_enabled": False}, "folder_off"])
def test_turning_auto_sync_off_takes_its_waiting_sync_out(life, client, change):
    waiting = _behind_a_download(life)
    if change == "folder_off":
        change = {"vault_sync_schedule": {life.folder: "off"}}
    assert client.post("/api/config", json=change).status_code == 200
    gone = [e for e in life.events if e.get("job_id") == waiting["id"]]
    assert gone == [{**gone[0], "status": "cancelled", "quiet": True}]   # the Queue shows it removed
    life.site.gate.set()
    assert jobs.manager.wait_idle(10)
    assert PL not in life.site.runs and life.stamp() is None


def test_a_sync_the_user_started_stays_when_auto_sync_is_turned_off(life, client):
    life.site.gate = threading.Event()
    jobs.manager.enqueue("https://videos.example/watch?v=1", str(Path(life.folder).parent), {}, label="a download")
    by_hand = server._enqueue_vault_sync(life.folder)        # the folder's SYNC NOW
    assert client.post("/api/config", json={"auto_sync_enabled": False}).status_code == 200
    life.site.gate.set()
    assert jobs.manager.wait_idle(10)
    assert PL in life.site.runs and life.stamp() is not None
    assert not any(e.get("job_id") == by_hand["id"] and e["status"] == "cancelled" for e in life.events)


def test_a_folder_waiting_out_a_failure_isn_t_retried_once_auto_sync_is_off(life):
    life.clock.set("2026-12-01 03:01")
    life.site.down = True
    assert life.tick() == [life.folder]
    update_config(lambda c: c.update(auto_sync_enabled=False))
    assert life.live("2026-12-03 12:00") == []
    assert life.card() == {"path": life.folder, "sync_failures": 1}      # no "retries in": it won't
