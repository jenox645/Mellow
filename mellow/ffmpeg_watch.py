"""The processes yt-dlp starts during a download: ffmpeg cutting a clip or
chapters (FFmpegFD, also HLS through ffmpeg), an external downloader (aria2c,
curl…), ffmpeg merging or converting afterwards (the FFmpeg* postprocessors).

yt-dlp waits for them without calling a progress hook, and CANCEL is raised
from a progress hook: a 10-minute clip of a long video went on being cut for
minutes after CANCEL, and the page showed no progress meanwhile.

`watching(cancel_event, on_progress, pause_event)` around a download makes every such
process started in that thread wait in short steps. While pause_event is set
the process is suspended (SIGSTOP / NtSuspendProcess): PAUSE blocked only in a
progress hook, and ffmpeg went on cutting a clip under a page that said PAUSED.
On cancel the process is
killed, the file it was writing is removed (a half-written `.part`, or the
converted file a postprocessor hadn't finished), and DownloadCancelled is raised
where yt-dlp waited, exactly as a hook's cancel is. A download's ffmpeg also gets `-reconnect`
before each http(s) input (`with_reconnect`): without it a connection dropped
mid-clip (a network blip, or one a server closed during a long PAUSE) ended
the clip there, and ffmpeg exited 0 with 2.5 s of a 30 s clip. It also
writes `-progress` lines, handed to `on_progress(seconds_done, clip_seconds,
bytes_written)` (clip_seconds = its `-t`, None without one).

`install()` swaps yt-dlp's `Popen` for these in the two modules that run them.
Outside `watching()` (analyze, a direct call) they behave as yt-dlp's own, but for
`with_output_format`: ffmpeg is told the format of a file whose ending it doesn't know.
"""
from __future__ import annotations

import contextlib
import functools
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable

import yt_dlp

from .constants import FFMPEG_WATCH_POLL_SECS

log = logging.getLogger(__name__)

STOP_WAIT_SECS = 5   # a killed process is gone at once; never hang the worker on one that isn't

_local = threading.local()
# Processes suspended by PAUSE. Windows keeps a suspended child suspended after
# its parent exits, holding its file open: resume_all() lets them go on
_suspended: set = set()
_suspended_lock = threading.Lock()
_releasing = False   # the app is quitting: suspend nothing more


class Watch:
    def __init__(self, cancel_event: threading.Event,
                 on_progress: Callable[[float | None, float | None, int | None], None] | None,
                 pause_event: threading.Event | None = None) -> None:
        self.cancel_event = cancel_event
        self.on_progress = on_progress
        self.pause_event = pause_event

    def paused(self) -> bool:
        return (self.pause_event is not None and self.pause_event.is_set()
                and not self.cancel_event.is_set())


def current() -> Watch | None:
    return getattr(_local, "watch", None)


@contextlib.contextmanager
def watching(cancel_event: threading.Event,
             on_progress: Callable[[float | None, float | None, int | None], None] | None = None,
             pause_event: threading.Event | None = None):
    """Processes yt-dlp starts in this thread stop on cancel_event and wait while
    pause_event is set."""
    previous = current()
    _local.watch = Watch(cancel_event, on_progress, pause_event)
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


# ffmpeg's http options, in the order wanted: `reconnect` (an early end of the
# answer: ask again from there) from ffmpeg 2.x, `reconnect_on_network_error`
# (a reset or timed-out connection) from 4.4. Only those the build has are passed:
# an unknown one is an error that fails the download.
RECONNECT_OPTIONS = ("reconnect", "reconnect_on_network_error")


@functools.lru_cache(maxsize=8)
def reconnect_args(ffmpeg: str) -> tuple[str, ...]:
    """The -reconnect options this ffmpeg build takes on an http(s) input, or none."""
    try:
        out, _, _ = yt_dlp.utils.Popen.run([ffmpeg, "-hide_banner", "-h", "protocol=http"], text=True,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           stdin=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning(f"couldn't ask {ffmpeg} for its http options: {exc}")
        return ()
    have = [o for o in RECONNECT_OPTIONS if re.search(rf"^\s*-{o}\s", out or "", re.M)]
    if "reconnect" not in have:
        log.warning(f"{ffmpeg} has no -reconnect: a dropped connection ends a clip early")
        return ()
    return tuple(a for o in have for a in (f"-{o}", "1"))


def with_reconnect(args):
    """An ffmpeg command line with the reconnect options before each http(s) input."""
    if not _is_ffmpeg(args):
        return args
    extra = None
    out = []
    for i, a in enumerate(args):
        if a == "-i" and i + 1 < len(args) and re.match(r"https?://", str(args[i + 1]), re.I):
            if extra is None:
                extra = reconnect_args(str(args[0]))
            out += extra
        out.append(a)
    return out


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


# What ffmpeg can't tell from a file's ending. Without it the step after the download (tags,
# cover) failed, and a file that was saved and in the Vault was shown as FAILED
OUTPUT_FORMATS = {"weba": "webm", "mk3d": "matroska", "ogx": "ogg", "vorbis": "ogg", "divx": "avi",
                  "m4r": "mp4", "f4a": "mp4", "f4b": "mp4", "alac": "mp4", "mp4a": "mp4"}
# yt-dlp's own `-f` for a clip is the ending itself when its table lacks it: ffmpeg knows no such
# format, or another one (`m4v` is a bare MPEG-4 stream)
CLIP_FORMATS = {**OUTPUT_FORMATS, "m4b": "mp4", "m4v": "mp4", "m2ts": "mpegts", "aif": "aiff"}


def with_output_format(args):
    """An ffmpeg command line that names its output's format when the file's ending doesn't."""
    out = output_file(args)
    fmt = OUTPUT_FORMATS.get(out.suffix.lower().lstrip(".")) if out else None
    if not fmt:
        return args
    after_inputs = max((i for i, a in enumerate(args) if a == "-i"), default=0) + 2
    if "-f" in args[after_inputs:-1]:
        return args
    return [*args[:-1], "-f", fmt, args[-1]]


class WatchedPopen(yt_dlp.utils.Popen):
    """yt-dlp's Popen that, inside watching(), stops on cancel (see the module doc)."""
    _CLIP_PROGRESS = False   # write and report ffmpeg's -progress
    _RECONNECT = False       # ffmpeg asks again when its http input ends early

    def __init__(self, args, *remaining, **kwargs):
        self._mellow_watch = current()
        self._mellow_stopped = False
        self._mellow_suspended = False
        self._mellow_progress: str | None = None
        self._mellow_offset = 0
        self._mellow_clip: float | None = None
        self._mellow_done: float | None = None   # the furthest media time reported
        self._mellow_output: Path | None = None
        watch = self._mellow_watch
        args = with_output_format(args)
        if watch is not None:
            self._mellow_output = output_file(args)
            if self._RECONNECT:
                args = with_reconnect(args)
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
        if self._mellow_watch.paused() != self._mellow_suspended and not _releasing:
            self._suspend(not self._mellow_suspended)
        if self._mellow_progress and not self._mellow_suspended:
            self._report()
        if self._mellow_watch.cancel_event.is_set():
            self._stop()
            raise yt_dlp.utils.DownloadCancelled()

    def _suspend(self, suspend: bool) -> None:
        """PAUSE: stop the process where it is; RESUME: let it go on."""
        try:
            _set_suspended(self, suspend)
        except OSError as exc:
            # Gone already (wait() sees it next), or not ours to stop: it runs on
            log.warning(f"couldn't {'suspend' if suspend else 'resume'} process {self.pid}: {exc}")
            return
        self._mellow_suspended = suspend
        with _suspended_lock:
            (_suspended.add if suspend else _suspended.discard)(self)
        log.info(f"{'paused' if suspend else 'resumed'} process {self.pid}")

    def _report(self) -> None:
        stats, self._mellow_offset = read_progress(self._mellow_progress, self._mellow_offset)
        if not stats:
            return
        us = _number(stats.get("out_time_us") or stats.get("out_time_ms"))   # both are µs
        size = _number(stats.get("total_size"))
        done = us / 1e6 if us is not None and us >= 0 else None
        if done is not None:
            # ffmpeg's last report can give an earlier time than the one before
            # (a clip's 97 %, then 88 % as it ended): the bar never goes back
            self._mellow_done = done = max(done, self._mellow_done or 0.0)
        try:
            self._mellow_watch.on_progress(done,
                                           self._mellow_clip,
                                           int(size) if size is not None and size >= 0 else None)
        except Exception:
            log.exception("ffmpeg progress report failed")

    def _stop(self) -> None:
        """Cancelled: end the process and drop what it was writing."""
        self._mellow_stopped = True
        # A suspended process is killed all the same (SIGKILL, TerminateProcess)
        with _suspended_lock:
            _suspended.discard(self)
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


def resume_all() -> None:
    """The app is quitting: every process PAUSE suspended goes on (as a running
    one would after the app has gone), and none is suspended any more. On Linux
    and macOS the system does it too (an orphaned stopped process gets SIGCONT),
    Windows doesn't."""
    global _releasing
    _releasing = True
    with _suspended_lock:
        procs = list(_suspended)
        _suspended.clear()
    for proc in procs:
        try:
            _set_suspended(proc, False)
        except OSError:
            pass   # ended meanwhile


def _set_suspended(proc: subprocess.Popen, suspend: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        ntdll = ctypes.WinDLL("ntdll")
        call = ntdll.NtSuspendProcess if suspend else ntdll.NtResumeProcess
        call.argtypes = [ctypes.c_void_p]
        call.restype = ctypes.c_long
        status = call(ctypes.c_void_p(int(proc._handle)))
        if status < 0:   # an NTSTATUS error
            raise OSError(f"NTSTATUS {status & 0xFFFFFFFF:#x}")
    else:
        os.kill(proc.pid, signal.SIGSTOP if suspend else signal.SIGCONT)


class DownloaderPopen(WatchedPopen):
    """FFmpegFD's and the external downloaders' processes: ffmpeg reports progress
    and reconnects."""
    _CLIP_PROGRESS = True
    _RECONNECT = True


def install() -> bool:
    """Make yt-dlp start its download and postprocessing processes through these."""
    from yt_dlp.downloader import external
    from yt_dlp.postprocessor import ffmpeg as ffmpeg_pp
    for ext, fmt in CLIP_FORMATS.items():
        ffmpeg_pp.EXT_TO_OUT_FORMATS.setdefault(ext, fmt)
    ok = True
    for module, cls in ((external, DownloaderPopen), (ffmpeg_pp, WatchedPopen)):
        found = getattr(module, "Popen", None)
        if found is yt_dlp.utils.Popen:
            module.Popen = cls
        elif not (isinstance(found, type) and issubclass(found, WatchedPopen)):
            ok = False
            log.warning(f"{module.__name__} has no Popen to watch: CANCEL waits for its processes")
    return ok
