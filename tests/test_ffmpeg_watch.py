"""CANCEL reaches the processes yt-dlp waits for (mellow/ffmpeg_watch.py).

A clip, chapters, an HLS stream, a merge or a conversion run in an ffmpeg
process that calls no progress hook, and CANCEL was raised from a hook: it did
nothing until ffmpeg had finished. These start real processes (a Python sleep,
and ffmpeg where it's installed).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import yt_dlp

from mellow import downloader, ffmpeg_locate, ffmpeg_watch  # noqa: F401  (downloader installs the watch)

# The processes are the interpreter itself: a venv's python.exe on Windows is a launcher
# that runs the real one as a child, and stopping the launcher stops nothing
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
SLEEPER = [PYTHON, "-c", "import time; time.sleep(30)"]
CANCEL_AFTER_SECS = 0.4
STOPPED_WITHIN_SECS = 3
# What the app runs: a package manager's shim swapped for its ffmpeg (ffmpeg_locate)
FFMPEG = shutil.which("ffmpeg") and ffmpeg_locate._real_executable(shutil.which("ffmpeg"))
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg on PATH")


def _cancel_soon(event: threading.Event, after: float = CANCEL_AFTER_SECS) -> None:
    threading.Timer(after, event.set).start()


def test_yt_dlp_starts_its_download_and_postprocessing_processes_through_the_watch():
    from yt_dlp.downloader import external
    from yt_dlp.postprocessor import ffmpeg as ffmpeg_pp
    assert external.Popen is ffmpeg_watch.DownloaderPopen
    assert ffmpeg_pp.Popen is ffmpeg_watch.WatchedPopen
    assert ffmpeg_watch.install()   # again: nothing changes, still installed


def test_outside_a_download_a_process_is_waited_for_as_usual():
    with ffmpeg_watch.WatchedPopen([PYTHON, "-c", "print('hi')"], stdout=subprocess.PIPE) as proc:
        out, _ = proc.communicate()
    assert out.strip() == b"hi" and proc.returncode == 0


def test_cancel_kills_a_process_yt_dlp_waits_for():
    """FFmpegFD's way: Popen(...) then proc.wait()"""
    cancel = threading.Event()
    with ffmpeg_watch.watching(cancel):
        proc = ffmpeg_watch.DownloaderPopen(SLEEPER)
        _cancel_soon(cancel)
        t0 = time.monotonic()
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            with proc:
                proc.wait()
    assert time.monotonic() - t0 < STOPPED_WITHIN_SECS
    assert proc.poll() is not None


def test_cancel_kills_a_process_yt_dlp_runs_and_reads():
    """The postprocessors' and aria2c's way: Popen.run(...) (communicate)"""
    cancel = threading.Event()
    with ffmpeg_watch.watching(cancel):
        _cancel_soon(cancel)
        t0 = time.monotonic()
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            ffmpeg_watch.WatchedPopen.run(SLEEPER, text=True, stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert time.monotonic() - t0 < STOPPED_WITHIN_SECS


def test_a_process_that_ends_before_any_cancel_gives_its_output():
    cancel = threading.Event()
    with ffmpeg_watch.watching(cancel):
        out, _, code = ffmpeg_watch.WatchedPopen.run(
            [PYTHON, "-c", "import time; time.sleep(0.6); print('done')"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert out.strip() == "done" and code == 0


def test_each_thread_has_its_own_download():
    """Two jobs at once: cancelling one leaves the other's process alone."""
    mine, theirs = threading.Event(), threading.Event()
    result = {}

    def other():
        with ffmpeg_watch.watching(theirs):
            result["out"] = ffmpeg_watch.WatchedPopen.run(
                [PYTHON, "-c", "import time; time.sleep(1.2); print('ok')"],
                text=True, stdout=subprocess.PIPE)[0]

    t = threading.Thread(target=other)
    t.start()
    with ffmpeg_watch.watching(mine):
        _cancel_soon(mine)
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            ffmpeg_watch.WatchedPopen.run(SLEEPER)
    t.join(10)
    assert result["out"].strip() == "ok"
    assert ffmpeg_watch.current() is None


@pytest.mark.parametrize("args, out", [
    (["/usr/bin/ffmpeg", "-y", "-i", "file:/m/a.webm", "-c", "copy", "file:/m/a.temp.mp4"], "/m/a.temp.mp4"),
    (["C:\\ff\\ffmpeg.exe", "-i", "http://x/v", "-t", "5", "file:C:\\m\\Clip.mp4.part"], "C:\\m\\Clip.mp4.part"),
    (["ffmpeg", "-i", "file:/m/a.mp4"], None),                    # reads only (yt-dlp's codec probe)
    (["ffprobe", "-show_streams", "file:/m/a.mp4"], None),        # never ffprobe's input
    (["ffmpeg", "-i", "x", "-f", "mp4", "-"], None),              # to stdout
    (["ffmpeg", "-i", "/m/a.mp4", "/m/a.mp4"], None),             # its own input
    (["aria2c", "-o", "a.part", "http://x"], None),
])
def test_the_file_a_cancelled_ffmpeg_was_writing(args, out):
    found = ffmpeg_watch.output_file(args)
    assert (str(found) if found else None) == (str(Path(out)) if out else None)


def test_a_clip_length_is_read_from_its_command_line():
    assert ffmpeg_watch.clip_seconds(["ffmpeg", "-ss", "10.0", "-t", "280.0", "-i", "u", "o"]) == 280.0
    assert ffmpeg_watch.clip_seconds(["ffmpeg", "-ss", "10", "-i", "u", "o"]) is None


def test_progress_lines_are_read_whole_and_newest_last(tmp_path):
    f = tmp_path / "p"
    f.write_bytes(b"out_time_us=1000000\ntotal_size=10\nprogress=continue\nout_time_us=2000000\ntotal_si")
    stats, offset = ffmpeg_watch.read_progress(str(f), 0)
    assert stats == {"out_time_us": "2000000", "total_size": "10", "progress": "continue"}
    with open(f, "ab") as fh:
        fh.write(b"ze=20\n")
    stats, offset = ffmpeg_watch.read_progress(str(f), offset)
    assert stats == {"total_size": "20"} and offset == f.stat().st_size
    assert ffmpeg_watch.read_progress(str(tmp_path / "gone"), 0) == ({}, 0)


def test_a_clip_s_progress_never_steps_back(tmp_path):
    """ffmpeg's last report can give an earlier media time than the one before
    (CI: 85.8 %, 88.1 %, 91.3 %, 94.2 %, 97.0 %, then 88.0 % as ffmpeg ended):
    the panel's bar went back before COMPLETE. A process's time only goes forward."""
    f = tmp_path / "p"
    f.write_bytes(b"")
    reports = []
    with ffmpeg_watch.watching(threading.Event(), lambda done, clip, size: reports.append(done)):
        proc = object.__new__(ffmpeg_watch.DownloaderPopen)   # its progress bookkeeping alone
        proc._mellow_watch = ffmpeg_watch.current()
        proc._mellow_progress, proc._mellow_offset, proc._mellow_clip = str(f), 0, 30.0
        proc._mellow_done = None
        for us, size in ((25_000_000, 100), (29_100_000, 200), (26_400_000, 300)):
            with open(f, "ab") as fh:
                fh.write(f"total_size={size}\nout_time_us={us}\nprogress=continue\n".encode())
            proc._report()
    assert reports == [25.0, 29.1, 29.1]


def _paced_ffmpeg(out: Path, secs: int = 20) -> list[str]:
    """ffmpeg writing `secs` of video at real-time speed (-re): a long clip being cut."""
    return [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-re",
            "-f", "lavfi", "-i", f"testsrc=size=64x48:rate=10:duration={secs}",
            "-t", str(secs), "-c:v", "mpeg4", "-f", "mp4", f"file:{out}"]


@needs_ffmpeg
def test_a_cancelled_clip_stops_reports_progress_and_leaves_no_part_file(tmp_path):
    out = tmp_path / "Clip.mp4.part"
    cancel, reports = threading.Event(), []
    with ffmpeg_watch.watching(cancel, lambda done, clip, size: reports.append((done, clip, size))):
        proc = ffmpeg_watch.DownloaderPopen(_paced_ffmpeg(out), stdin=subprocess.PIPE)
        _cancel_soon(cancel, 2.0)
        t0 = time.monotonic()
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            with proc:
                proc.wait()
    assert time.monotonic() - t0 < 2.0 + STOPPED_WITHIN_SECS
    assert proc.poll() is not None
    assert not out.exists()
    assert proc.args[1] == "-progress" and not Path(proc.args[2][len("file:"):]).exists()
    assert reports, "no progress while ffmpeg ran"
    done, clip, _ = reports[-1]
    assert clip == 20 and 0 < done < 20


@needs_ffmpeg
def test_a_postprocessor_conversion_stops_on_cancel_and_drops_its_output(tmp_path):
    """FFmpegExtractAudio, the merger, loudnorm…: FFmpegPostProcessor.run_ffmpeg"""
    src = tmp_path / "Song.wav"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=duration=20", str(src)], check=True)
    out = tmp_path / "Song.mp3"
    pp = yt_dlp.postprocessor.FFmpegPostProcessor(yt_dlp.YoutubeDL({"ffmpeg_location": FFMPEG, "quiet": True}))
    cancel = threading.Event()
    with ffmpeg_watch.watching(cancel):
        _cancel_soon(cancel, 1.0)
        t0 = time.monotonic()
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            # -re: converted at real-time speed, as slowly as a long file's loudnorm
            pp.real_run_ffmpeg([(str(src), ["-re"])], [(str(out), ["-c:a", "libmp3lame"])])
    assert time.monotonic() - t0 < 1.0 + STOPPED_WITHIN_SECS
    assert not out.exists()
    assert src.exists()   # what it read stays


# Counts to 40 in a file, a step every 50 ms (about 2 s when it isn't stopped)
# Counts to 40 in ~2 s, writing each number whole (a new file renamed over the old one), so a
# process stopped mid-write never reads as 0
COUNTER = [PYTHON, "-c",
           "import os, sys, time\nfor n in range(1, 41):\n"
           "    open(sys.argv[1] + '.new', 'w').write(str(n))\n    os.replace(sys.argv[1] + '.new', sys.argv[1])\n"
           "    time.sleep(0.05)\nprint('done')"]
WAIT_FOR_SECS = 30   # what the pause test waits for happens in well under a second; a slow runner gets room


def _count(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8") or 0)
    except (OSError, ValueError):
        return 0


def _wait_for(condition, what: str) -> None:
    deadline = time.monotonic() + WAIT_FOR_SECS
    while not condition():
        assert time.monotonic() < deadline, f"no {what} after {WAIT_FOR_SECS} s"
        time.sleep(0.02)


def test_pause_stops_a_process_where_it_is_and_resume_lets_it_finish(tmp_path):
    """PAUSE during a clip: ffmpeg went on cutting while the page said PAUSED.

    Each step waits for what it needs (the count started, the process stopped) instead of sleeping
    a fixed time: on a slow runner the interpreter took longer to start than the old 0.5 s (#204's
    macOS run). Only the stopped stretch is a fixed 0.5 s (10 of the counter's steps): a process
    that is stopped can't count however long it is watched."""
    count = tmp_path / "n"
    cancel, pause = threading.Event(), threading.Event()
    seen, failure = [], []

    def pause_a_while():
        try:
            _wait_for(lambda: _count(count) > 0, "count from the process")
            pause.set()
            _wait_for(lambda: ffmpeg_watch._suspended, "stopped process")   # at its next check
            seen.append(_count(count))
            time.sleep(0.5)
            seen.append(_count(count))
        except AssertionError as exc:
            failure.append(exc)
        finally:
            pause.clear()

    t = threading.Thread(target=pause_a_while)
    with ffmpeg_watch.watching(cancel, None, pause):
        t.start()
        out, _, code = ffmpeg_watch.WatchedPopen.run(COUNTER + [str(count)], text=True, stdout=subprocess.PIPE)
    t.join(WAIT_FOR_SECS)
    assert not failure, failure
    assert code == 0 and out.strip() == "done"
    assert 0 < seen[0] < 40, seen
    assert seen[0] == seen[1], f"it went on while paused: {seen}"
    assert _count(count) == 40
    assert not ffmpeg_watch._suspended   # resumed, and forgotten once it ended


def test_cancel_while_paused_kills_the_stopped_process():
    cancel, pause = threading.Event(), threading.Event()
    pause.set()
    with ffmpeg_watch.watching(cancel, None, pause):
        proc = ffmpeg_watch.DownloaderPopen(SLEEPER)
        _cancel_soon(cancel, 0.8)
        t0 = time.monotonic()
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            with proc:
                proc.wait()
    assert time.monotonic() - t0 < STOPPED_WITHIN_SECS
    assert proc.poll() is not None


def test_a_pause_outside_this_download_leaves_its_process_running(tmp_path):
    """No pause_event (a direct call): the process isn't stopped by anyone's pause."""
    count = tmp_path / "n"
    downloader._pause_event.set()
    try:
        with ffmpeg_watch.watching(threading.Event()):
            out, _, code = ffmpeg_watch.WatchedPopen.run(COUNTER + [str(count)], text=True, stdout=subprocess.PIPE)
    finally:
        downloader._pause_event.clear()
    assert code == 0 and _count(count) == 40


HTTP_HELP_4_4 = """http AVOptions:
  -seekable          <boolean>    .D......... control seekability of connection (default auto)
  -reconnect         <boolean>    .D......... auto reconnect after disconnect before EOF (default false)
  -reconnect_at_eof  <boolean>    .D......... auto reconnect at EOF (default false)
  -reconnect_on_network_error <boolean>    .D......... auto reconnect in case of tcp/tls error during connect (default false)
  -reconnect_streamed <boolean>    .D......... auto reconnect streamed / non seekable streams (default false)
"""


@pytest.fixture
def http_help(monkeypatch):
    """What `ffmpeg -h protocol=http` prints, made up per test"""
    ffmpeg_watch.reconnect_args.cache_clear()
    answer = {"out": HTTP_HELP_4_4}

    def run(args, **kwargs):
        if isinstance(answer["out"], Exception):
            raise answer["out"]
        return answer["out"], "", 0
    monkeypatch.setattr(yt_dlp.utils.Popen, "run", staticmethod(run))
    yield answer
    ffmpeg_watch.reconnect_args.cache_clear()


def test_ffmpeg_reconnects_on_each_web_input_and_never_on_a_file(http_help):
    """A dropped connection ended a clip early: ffmpeg exited 0 with 2.5 s of 30."""
    args = ["/usr/bin/ffmpeg", "-y", "-ss", "5", "-t", "30", "-i", "https://cdn.example/v.mp4",
            "-headers", "X: y\r\n", "-i", "http://cdn.example/a.m4a", "-i", "/tmp/cover.jpg",
            "-c", "copy", "file:/tmp/out.mp4.part"]
    out = ffmpeg_watch.with_reconnect(args)
    reconnect = ["-reconnect", "1", "-reconnect_on_network_error", "1"]
    assert out == ["/usr/bin/ffmpeg", "-y", "-ss", "5", "-t", "30", *reconnect, "-i", "https://cdn.example/v.mp4",
                   "-headers", "X: y\r\n", *reconnect, "-i", "http://cdn.example/a.m4a", "-i", "/tmp/cover.jpg",
                   "-c", "copy", "file:/tmp/out.mp4.part"]
    # Not ffmpeg (aria2c), or no web input: untouched
    assert ffmpeg_watch.with_reconnect(["aria2c", "-i", "https://x"]) == ["aria2c", "-i", "https://x"]
    assert ffmpeg_watch.with_reconnect(["ffmpeg", "-i", "/a.mp4", "/b.mp3"]) == ["ffmpeg", "-i", "/a.mp4", "/b.mp3"]


def test_only_the_reconnect_options_this_ffmpeg_has_are_passed(http_help):
    """An option a build doesn't have fails the whole download ("Option not found")."""
    http_help["out"] = "http AVOptions:\n  -reconnect         <boolean>    .D...... auto reconnect\n"   # before 4.4
    assert ffmpeg_watch.reconnect_args("ffmpeg-old") == ("-reconnect", "1")
    http_help["out"] = "Unknown protocol 'http'.\n"                                                 # no network build
    assert ffmpeg_watch.reconnect_args("ffmpeg-nonet") == ()
    assert ffmpeg_watch.with_reconnect(["ffmpeg-nonet", "-i", "https://x", "o"]) == ["ffmpeg-nonet", "-i", "https://x", "o"]
    http_help["out"] = OSError("gone")
    assert ffmpeg_watch.reconnect_args("ffmpeg-gone") == ()


@needs_ffmpeg
def test_the_real_ffmpeg_names_its_reconnect_options():
    ffmpeg_watch.reconnect_args.cache_clear()
    assert ffmpeg_watch.reconnect_args(FFMPEG)[:2] == ("-reconnect", "1")


@pytest.fixture
def quitting():
    yield
    ffmpeg_watch._releasing = False


def test_quitting_while_paused_lets_the_suspended_process_go_on(tmp_path, quitting):
    """Windows keeps a suspended child suspended after its parent exits, holding its
    file open: the app releases every process PAUSE suspended when it quits."""
    count = tmp_path / "n"
    cancel, pause = threading.Event(), threading.Event()
    pause.set()
    seen = []

    def quit_a_while_later():
        time.sleep(1.0)                       # suspended at the first check, long before 40
        seen.append(_count(count))
        ffmpeg_watch.resume_all()

    t = threading.Thread(target=quit_a_while_later)
    with ffmpeg_watch.watching(cancel, None, pause):
        t.start()
        out, _, code = ffmpeg_watch.WatchedPopen.run(COUNTER + [str(count)], text=True, stdout=subprocess.PIPE)
    t.join(5)
    assert seen[0] < 40, seen
    assert code == 0 and _count(count) == 40      # it went on although PAUSE was still on
    assert not ffmpeg_watch._suspended


def test_closing_the_app_releases_paused_downloads():
    import main
    with patch("mellow.session.stop_instance"), patch("mellow.ffmpeg_watch.resume_all") as release:
        main._stop_instance()
    release.assert_called_once()
