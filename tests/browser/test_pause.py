"""PAUSE while ffmpeg cuts a clip or chapters, through the real app (#147).

yt-dlp hands a clip to ffmpeg (FFmpegFD), which calls no progress hook, and PAUSE
blocked only in a progress hook: the page said PAUSED while ffmpeg went on
downloading and cutting. The media site serves the 40-second clip slowly (/crawl/).
"""
from __future__ import annotations

import json
import queue
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from test_cancel import CHAPTERS, CLIP, Events, _call, _ffmpeg_children, needs_proc

pytestmark = pytest.mark.browser

PAUSED_FOR_SECS = 4


@pytest.fixture
def events():
    stream = Events()
    yield stream
    stream.close()


def _listen(stream: Events, secs: float) -> None:
    """Take in what the app sends for `secs` (stream.seen)."""
    deadline = time.monotonic() + secs
    while (left := deadline - time.monotonic()) > 0:
        try:
            stream.seen.append((time.monotonic(), stream._q.get(timeout=min(left, 0.2))))
        except queue.Empty:
            pass


def _clip_done(stream: Events, job_id: str, since: float = 0) -> list[float]:
    return [e["clip_done"] for t, e in stream.of(job_id, "downloading") if t > since and e.get("clip_done") is not None]


def _duration(path: Path) -> float:
    out = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True, encoding="utf-8").stdout
    return float(json.loads(out)["format"]["duration"])


@needs_proc
@pytest.mark.parametrize("cut", [CLIP, CHAPTERS], ids=["clip", "chapters"])
def test_pause_stops_ffmpeg_cutting_a_clip(app_url, media_site, downloads, events, cut):
    from mellow import jobs
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4",
                                              "mode": "video", "quality": "best", "container": "mp4", **cut})["job_id"]
    events.until(job_id, lambda e: e.get("status") == "downloading" and (e.get("clip_done") or 0) > 0)
    assert _ffmpeg_children(), "ffmpeg isn't cutting the clip"

    _call(app_url, "/api/download/pause", {})
    _listen(events, 1)                                # a report already on its way
    at_pause, t_paused = max(_clip_done(events, job_id)), time.monotonic()
    _listen(events, PAUSED_FOR_SECS)
    # ffmpeg cut nothing more while paused (it went on to 14.8 s of 30 in 6 s)
    moved = _clip_done(events, job_id, t_paused)
    assert not moved or max(moved) <= at_pause + 0.5, f"ffmpeg went on cutting while paused: {at_pause} → {moved}"
    status = {j["id"]: j["status"] for j in _call(app_url, "/api/queue/status")["jobs"]}
    assert status[job_id] == "active"

    _call(app_url, "/api/download/resume", {})
    done = events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))
    assert done["status"] == "complete", done
    assert jobs.manager.wait_idle(10)
    assert _ffmpeg_children() == []
    (clip,) = [p for p in downloads.iterdir() if p.suffix == ".mp4"]
    assert abs(_duration(clip) - 30) < 1.5, _duration(clip)   # the whole 0:05–0:35, nothing lost


@needs_proc
def test_cancel_while_paused_stops_ffmpeg(app_url, media_site, downloads, events):
    from mellow import jobs
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4",
                                              "mode": "video", "quality": "best", "container": "mp4", **CLIP})["job_id"]
    events.until(job_id, lambda e: e.get("status") == "downloading" and (e.get("clip_done") or 0) > 0)
    _call(app_url, "/api/download/pause", {})
    time.sleep(1)
    t0 = time.monotonic()
    _call(app_url, f"/api/queue/{job_id}/cancel", {})
    assert events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))["status"] == "cancelled"
    assert time.monotonic() - t0 < 3
    assert jobs.manager.wait_idle(10)
    assert _ffmpeg_children() == []
    assert sorted(p.name for p in downloads.iterdir()) == []

    # The pause ended with the queue: the next download runs
    after = _call(app_url, "/api/download", {"url": f"{media_site}/clip.mp4", "mode": "video",
                                             "quality": "best", "container": "mp4"})["job_id"]
    assert events.until(after, lambda e: e.get("status") in ("complete", "error", "cancelled"))["status"] == "complete"


@pytest.mark.parametrize("cut", [CLIP, CHAPTERS], ids=["clip", "chapters"])
def test_a_connection_dropped_while_ffmpeg_cuts_gives_the_whole_clip(app_url, media_site, downloads, events, cut):
    """A stopped ffmpeg's connection can be dropped by the server during a long PAUSE, and a
    network drops one any time. ffmpeg took the early end for the end of the video: a 2.5 s
    "complete" clip of 0:05–0:35. It now asks again from where it got to (-reconnect)."""
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/drop/long.mp4",
                                              "mode": "video", "quality": "best", "container": "mp4", **cut})["job_id"]
    done = events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))
    assert done["status"] == "complete", done
    (clip,) = [p for p in downloads.iterdir() if p.suffix == ".mp4"]
    assert abs(_duration(clip) - 30) < 1.5, f"{_duration(clip):.1f} s of 30"


def test_a_clip_that_comes_out_short_is_an_error_not_a_complete(app_url, media_site, downloads, events):
    """When every reconnect fails (the network gone for minutes, a link that expired during a
    long PAUSE) ffmpeg still exits 0 with what it had. The page says the video lasts 40 s and
    the clip asked is 0:00–0:30, but the file has 3 s: the download is an error that says so,
    and the short file isn't left as if it were the clip."""
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/claims/40/second", "mode": "video",
                                              "quality": "best", "container": "mp4",
                                              "start_time": "0:00", "end_time": "0:30"})["job_id"]
    done = events.until(job_id, lambda e: e.get("status") in ("complete", "error", "cancelled"))
    assert done["status"] == "error", done
    assert done.get("code") == "clip_short", done
    assert "3.0 s of 30.0 s" in done["message"], done["message"]
    assert not [p.name for p in downloads.iterdir() if p.suffix in (".mp4", ".part")]

    # Asked within what the video has: a whole clip, no error
    ok = _call(app_url, "/api/download", {"url": f"{media_site}/claims/3/second", "mode": "video",
                                          "quality": "best", "container": "mp4",
                                          "start_time": "0:00", "end_time": "0:30"})["job_id"]
    assert events.until(ok, lambda e: e.get("status") in ("complete", "error", "cancelled"))["status"] == "complete"
