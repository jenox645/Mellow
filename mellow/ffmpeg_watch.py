"""The processes yt-dlp starts during a download: ffmpeg cutting a clip or
chapters (FFmpegFD, also HLS through ffmpeg), an external downloader (aria2c,
curl…), ffmpeg merging or converting afterwards (the FFmpeg* postprocessors).

yt-dlp waits for them without calling a progress hook, and CANCEL is raised
from a progress hook: a 10-minute clip of a long video went on being cut for
minutes after CANCEL, and the page showed no progress meanwhile.

`watching(cancel_event, on_progress)` around a download makes every such
process started in that thread wait in short steps. On cancel the process is
killed, the file it was writing is removed (a half-written `.part`, or the
converted file a postprocessor hadn't finished), and DownloadCancelled is raised
where yt-dlp waited, exactly as a hook's cancel is. A download's ffmpeg also
writes `-progress` lines, handed to `on_progress(seconds_done, clip_seconds,
bytes_written)` (clip_seconds = its `-t`, None without one).

`install()` swaps yt-dlp's `Popen` for these in the two modules that run them.
Outside `watching()` (analyze, a direct call) they behave as yt-dlp's own.
"""
from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

import yt_dlp

from .constants import FFMPEG_WATCH_POLL_SECS

log = logging.getLogger(__name__)

STOP_WAIT_SECS = 5   # a killed process is gone at once; never hang the worker on one that isn't

_local = threading.local()


class Watch:
    def __init__(self, cancel_event: threading.Event,
                 on_progress: Callable[[float | None, float | None, int | None], None] | None) -> None:
        self.cancel_event = cancel_event
        self.on_progress = on_progress


def current() -> Watch | None:
    return getattr(_local, "watch", None)


@contextlib.contextmanager
def watching(cancel_event: threading.Event,
             on_progress: Callable[[float | None, float | None, int | None], None] | None = None):
    """Processes yt-dlp starts in this thread stop on cancel_event."""
    previous = current()
    _local.watch = Watch(cancel_event, on_progress)
    try:
        yield _local.watch
    finally:
        _local.watch = previous


def _is_ffmpeg(args) -> bool:
    """An ffmpeg command line (not ffprobe's)."""
    return (isinstance(args, (list, tuple)) and bool(args)
            and str(args[0]).replace("\\", "/").rsplit("/", 1)[-1].lower().startswith("ffmpeg"))


def output_file(args) -> Path | None:
    """The file an ffmpeg command writes: its last argument, never one it reads."""
    if not _is_ffmpeg(args) or len(args) < 3:
        return None
    last = str(args[-1])
    if str(args[-2]) == "-i" or last in ("-", "pipe:") or "://" in last:
        return None
    if last in {str(args[i + 1]) for i, a in enumerate(args[:-1]) if a == "-i"}:
        return None
    return Path(last[len("file:"):] if last.startswith("file:") else last)


def clip_seconds(args) -> float | None:
    """The length ffmpeg is told to write (`-t`), if any."""
    for i, a in enumerate(args[:-1]):
        if a == "-t":
            try:
                return float(args[i + 1])
            except (TypeError, ValueError):
                return None
    return None


def read_progress(path: str, offset: int) -> tuple[dict, int]:
    """The newest values of ffmpeg's `-progress` lines after offset, and the new offset."""
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return {}, offset
    end = data.rfind(b"\n")
    if end < 0:
        return {}, offset   # half a line: read it whole next time
    stats: dict = {}
    for line in data[:end].decode("utf-8", "replace").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            stats[key.strip()] = value.strip()
    return stats, offset + end + 1


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None   # "N/A" before the first frame


class WatchedPopen(yt_dlp.utils.Popen):
    """yt-dlp's Popen that, inside watching(), stops on cancel (see the module doc)."""
    _CLIP_PROGRESS = False   # write and report ffmpeg's -progress

    def __init__(self, args, *remaining, **kwargs):
        self._mellow_watch = current()
        self._mellow_stopped = False
        self._mellow_progress: str | None = None
        self._mellow_offset = 0
        self._mellow_clip: float | None = None
        self._mellow_output: Path | None = None
        watch = self._mellow_watch
        if watch is not None:
            self._mellow_output = output_file(args)
            if self._CLIP_PROGRESS and watch.on_progress and _is_ffmpeg(args):
                self._mellow_clip = clip_seconds(args)
                fd, name = tempfile.mkstemp(prefix="mellow-ffmpeg-", suffix=".progress")
                os.close(fd)
                self._mellow_progress = name
                # A global option: anywhere before the output works
                args = [args[0], "-progress", "file:" + name, *args[1:]]
        try:
            super().__init__(args, *remaining, **kwargs)
        except BaseException:
            self._forget_progress()
            raise

    def wait(self, timeout=None):
        if self._mellow_watch is None or timeout is not None or self._mellow_stopped:
            return super().wait(timeout)
        while True:
            try:
                return super().wait(FFMPEG_WATCH_POLL_SECS)
            except subprocess.TimeoutExpired:
                self._check()

    def communicate(self, input=None, timeout=None):
        if self._mellow_watch is None or timeout is not None or self._mellow_stopped:
            return super().communicate(input, timeout)
        while True:
            try:
                return super().communicate(input, FFMPEG_WATCH_POLL_SECS)
            except subprocess.TimeoutExpired:
                input = None   # sent with the first call; a retry may not send it again
                self._check()

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self._forget_progress()

    def _check(self) -> None:
        if self._mellow_progress:
            self._report()
        if self._mellow_watch.cancel_event.is_set():
            self._stop()
            raise yt_dlp.utils.DownloadCancelled()

    def _report(self) -> None:
        stats, self._mellow_offset = read_progress(self._mellow_progress, self._mellow_offset)
        if not stats:
            return
        us = _number(stats.get("out_time_us") or stats.get("out_time_ms"))   # both are µs
        size = _number(stats.get("total_size"))
        try:
            self._mellow_watch.on_progress(us / 1e6 if us is not None and us >= 0 else None,
                                           self._mellow_clip,
                                           int(size) if size is not None and size >= 0 else None)
        except Exception:
            log.exception("ffmpeg progress report failed")

    def _stop(self) -> None:
        """Cancelled: end the process and drop what it was writing."""
        self._mellow_stopped = True
        with contextlib.suppress(OSError):
            self.kill()   # yt-dlp's kill(timeout=0) sends it and doesn't wait
        try:
            subprocess.Popen.wait(self, STOP_WAIT_SECS)
        except subprocess.TimeoutExpired:
            log.warning(f"process {self.pid} still running {STOP_WAIT_SECS}s after it was killed")
        out = self._mellow_output
        if out is not None:
            try:
                out.unlink()
                log.info(f"cancelled: removed the unfinished {out.name}")
            except FileNotFoundError:
                pass
            except OSError as exc:
                log.warning(f"cancelled: couldn't remove the unfinished {out}: {exc}")

    def _forget_progress(self) -> None:
        name, self._mellow_progress = self._mellow_progress, None
        if name:
            with contextlib.suppress(OSError):
                os.unlink(name)


class DownloaderPopen(WatchedPopen):
    """FFmpegFD's and the external downloaders' processes: ffmpeg reports progress."""
    _CLIP_PROGRESS = True


def install() -> bool:
    """Make yt-dlp start its download and postprocessing processes through these."""
    from yt_dlp.downloader import external
    from yt_dlp.postprocessor import ffmpeg as ffmpeg_pp
    ok = True
    for module, cls in ((external, DownloaderPopen), (ffmpeg_pp, WatchedPopen)):
        found = getattr(module, "Popen", None)
        if found is yt_dlp.utils.Popen:
            module.Popen = cls
        elif not (isinstance(found, type) and issubclass(found, WatchedPopen)):
            ok = False
            log.warning(f"{module.__name__} has no Popen to watch: CANCEL waits for its processes")
    return ok
