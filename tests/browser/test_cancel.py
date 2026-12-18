"""CANCEL and progress for downloads yt-dlp hands to ffmpeg, through the real app.

A clip (start/end) or chosen chapters are cut by ffmpeg (yt-dlp's FFmpegFD),
which calls no progress hook: CANCEL did nothing until the whole clip was
done, and the page showed no progress meanwhile (the owner's 10-minute clip of
a 10-hour video). The media site serves the 40-second clip slowly (/crawl/), so
ffmpeg is still cutting when the test cancels.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

pytestmark = pytest.mark.browser

JOB_TIMEOUT_SECS = 120
STOPPED_WITHIN_SECS = 3


def _call(base: str, path: str, body: dict | None = None) -> dict:
    from conftest import signed_in
    data = None if body is None else json.dumps(body).encode()
    req = Request(base + path, data=data, method="GET" if body is None else "POST",
                  headers={**signed_in(), "Content-Type": "application/json"})
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read() or b"null")


class Events:
    """The app's progress stream, as a page receives it."""

    def __init__(self):
        from mellow import server
        self._server = server
        self._q = server._sse_subscribe()
        self.seen: list[tuple[float, dict]] = []

    def close(self):
        self._server._sse_unsubscribe(self._q)

    def until(self, job_id: str | None, check, timeout: float = JOB_TIMEOUT_SECS, any_job: bool = False) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                event = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            self.seen.append((time.monotonic(), event))
            if not any_job and event.get("job_id") != job_id:
                continue
            if check(event):
                return event
        pytest.fail(f"timed out; {job_id} sent {[e.get('status') for _, e in self.seen if e.get('job_id') == job_id]}")

    def of(self, job_id: str, status: str) -> list[tuple[float, dict]]:
        return [(t, e) for t, e in self.seen if e.get("job_id") == job_id and e.get("status") == status]


@pytest.fixture
def events():
    stream = Events()
    yield stream
    stream.close()


def _ffmpeg_children() -> list[str]:
    """ffmpeg processes this test process started (the app runs in it)."""
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
        except (OSError, ValueError, IndexError):
            continue
        if ppid == os.getpid() and "ffmpeg" in cmd.split(" ", 1)[0]:
            found.append(cmd)
    return found


needs_proc = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")

CLIP = {"start_time": "0:05", "end_time": "0:35"}
CHAPTERS = {"chapters": [{"index": 1, "title": "Middle", "start": 5, "end": 35}]}


@needs_proc
@pytest.mark.parametrize("cut", [CLIP, CHAPTERS], ids=["clip", "chapters"])
def test_cancel_stops_ffmpeg_cutting_a_clip(app_url, media_site, downloads, events, cut):
    from mellow import jobs
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4",
                                              "mode": "video", "quality": "best", "container": "mp4", **cut})["job_id"]
    events.until(job_id, lambda e: e.get("status") == "downloading")
    assert _ffmpeg_children(), "ffmpeg isn't cutting the clip"
    t0 = time.monotonic()
    _call(app_url, f"/api/queue/{job_id}/cancel", {})
    events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))
    took = time.monotonic() - t0
    assert [e["status"] for _, e in events.seen if e["status"] in ("complete", "error", "cancelled")] == ["cancelled"]
    assert took < STOPPED_WITHIN_SECS, f"CANCEL took {took:.1f}s"
    assert jobs.manager.wait_idle(10)
    assert _ffmpeg_children() == []
    # Nothing half-cut is left: no .part, no clip
    assert sorted(p.name for p in downloads.iterdir()) == []
    status = {j["id"]: j["status"] for j in _call(app_url, "/api/queue/status")["jobs"]}
    assert status[job_id] == "cancelled"

    # The next download works
    after = _call(app_url, "/api/download", {"url": f"{media_site}/clip.mp4", "mode": "video",
                                             "quality": "best", "container": "mp4"})["job_id"]
    assert events.until(after, lambda e: e.get("status") in ("complete", "error", "cancelled"))["status"] == "complete"
    assert [p.suffix for p in downloads.iterdir()] == [".mp4"]


def test_a_clip_shows_live_progress_until_it_is_done(app_url, media_site, downloads, events):
    """A clip's panel froze: ffmpeg sent nothing until the end. Now its media
    time against the clip's length, a few times a second."""
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4", "mode": "video",
                                              "quality": "best", "container": "mp4", **CLIP})["job_id"]
    end = events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))
    assert end["status"] == "complete", end
    progress = events.of(job_id, "downloading")
    assert len(progress) >= 5, progress
    times = [t for t, _ in progress]
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert max(gaps) < 3, f"no progress for {max(gaps):.1f}s"
    pcts = [e["pct"] for _, e in progress]
    assert pcts == sorted(pcts) and pcts[-1] > 50
    last = progress[-1][1]
    # The clip's time, not a size guessed from the bytes so far
    assert last["clip_length"] == 30 and 15 < last["clip_done"] <= 30 and last["total"] == 0
    assert last["current_item_title"] == "long"
    # The file is the 30-second clip
    assert end["file_size"] and Path(end["file_path"]).exists()


@needs_proc
def test_cancelling_several_running_and_queued_clips_at_once(app_url, media_site, downloads, events):
    """Three clips being cut (the most workers there are) and two waiting:
    each ends once, as cancelled, and nothing is left running or on disk."""
    from mellow import config, jobs
    config.update_config(lambda c: c.update(download_workers=3))
    ids = [_call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4", "mode": "video",
                                            "quality": "best", "container": "mp4", **CLIP,
                                            "file_name": f"clip {i}"})["job_id"] for i in range(5)]
    running = set()
    events.until(None, lambda e: e.get("status") == "downloading" and running.add(e["job_id"]) is None
                 and len(running) == 3, any_job=True)
    for job_id in ids:
        _call(app_url, f"/api/queue/{job_id}/cancel", {})
    assert jobs.manager.wait_idle(STOPPED_WITHIN_SECS * 3)
    for job_id in ids:
        if not any(e["status"] in ("complete", "error", "cancelled") for _, e in events.seen if e.get("job_id") == job_id):
            events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"), timeout=5)
    ends = {}
    for _, e in events.seen:
        if e.get("status") in ("complete", "error", "cancelled"):
            ends.setdefault(e["job_id"], []).append(e["status"])
    assert ends == {job_id: ["cancelled"] for job_id in ids}
    assert _ffmpeg_children() == []
    assert sorted(p.name for p in downloads.iterdir()) == []


@needs_proc
def test_fifty_quick_cancels_each_end_once(app_url, media_site, downloads, events):
    """DOWNLOAD then CANCEL straight away, fifty times: every job ends exactly
    once (some may finish first), and the queue is left idle and clean."""
    from mellow import jobs
    ids = []
    for i in range(50):
        job_id = _call(app_url, "/api/download", {"url": f"{media_site}/clip.mp4", "mode": "video", "quality": "best",
                                                  "container": "mp4", "file_name": f"quick {i}"})["job_id"]
        _call(app_url, f"/api/queue/{job_id}/cancel", {})
        ids.append(job_id)
    assert jobs.manager.wait_idle(JOB_TIMEOUT_SECS)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            events.seen.append((time.monotonic(), events._q.get(timeout=0.2)))
        except queue.Empty:
            break
    ends = {}
    for _, e in events.seen:
        if e.get("status") in ("complete", "error", "cancelled"):
            ends.setdefault(e.get("job_id"), []).append(e["status"])
    assert sorted(ends) == sorted(ids)
    assert all(len(v) == 1 for v in ends.values()), {k: v for k, v in ends.items() if len(v) != 1}
    assert _ffmpeg_children() == []
    assert not [p.name for p in downloads.iterdir() if p.suffix == ".part"]
    statuses = {j["id"]: j["status"] for j in _call(app_url, "/api/queue/status")["jobs"]}
    assert all(statuses.get(i, "cancelled") in ("cancelled", "complete") for i in ids)
