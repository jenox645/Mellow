"""Locate ffmpeg — every merge, conversion and embed step depends on it.

Search order: `ffmpeg_location` config override → PATH → a copy shipped next
to the app → the one GET FFMPEG installed (MANAGED_DIR, ffmpeg_install.py) →
well-known install folders. The folders matter because a process
keeps the PATH it was launched with: an ffmpeg installed while MellowDLP is
running (winget, chocolatey, scoop, Homebrew) would otherwise stay invisible
until a restart, and macOS GUI apps never see the shell's PATH at all.

On Windows a package manager's shim (Chocolatey's, Scoop's) is swapped for the
ffmpeg it starts (`_real_executable`): the shim runs it as a child process, so
CANCEL's kill and PAUSE's suspend (ffmpeg_watch.py) reached only the shim, and
ffmpeg went on cutting the clip.

Each candidate must start (`_wont_start`: `ffmpeg -version`, once per file): a
distribution upgrade can leave the one on PATH unable to load its libraries, and
it was reported as found while every merge failed. One that won't start is passed
over for the next; when none starts, ffmpeg is missing and `unusable()` says which
one wouldn't, and why (Config's FFmpeg row).
"""
from __future__ import annotations

import glob
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from .config import load_config
from .constants import FFMPEG_PROBE_TIMEOUT_SECS, FFMPEG_RECHECK_SECS, FFMPEG_START_TIMEOUT_SECS

log = logging.getLogger(__name__)

_EXE = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
# Where GET FFMPEG puts ffmpeg and ffprobe (ffmpeg_install.py)
MANAGED_DIR = Path.home() / ".mellow_dlp_ffmpeg"

_lock = threading.Lock()
_cached: str | None = None
_last_miss: float = 0.0
# The first ffmpeg found that wouldn't start, while none did: {path, reason}
_unusable: dict[str, str] | None = None
_start_checked: dict[tuple[str, int, int], str | None] = {}


def _candidate_dirs() -> list[Path]:
    here = Path(__file__).resolve().parent.parent  # the app folder, above this package
    dirs: list[Path] = [here, here / "ffmpeg", here / "ffmpeg" / "bin"]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        dirs += [exe_dir, exe_dir / "ffmpeg", exe_dir / "ffmpeg" / "bin"]
    dirs.append(MANAGED_DIR)
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            winget = Path(local) / "Microsoft" / "WinGet"
            dirs.append(winget / "Links")
            dirs += [Path(p) for p in glob.glob(str(winget / "Packages" / "*FFmpeg*" / "*" / "bin"))]
        dirs += [
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "chocolatey" / "bin",
            Path.home() / "scoop" / "shims",
            Path(r"C:\ffmpeg\bin"),
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ffmpeg" / "bin",
        ]
    else:
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/usr/bin"), Path("/snap/bin")]
    return dirs


def _candidates() -> Iterator[str]:
    """Every ffmpeg there is, in the order they're preferred."""
    override = str(load_config().get("ffmpeg_location") or "").strip()
    if override:
        p = Path(override)
        if p.is_dir():
            p = p / _EXE
        if p.is_file():
            yield str(p)
    on_path = shutil.which("ffmpeg")
    if on_path:
        yield on_path
    for d in _candidate_dirs():
        candidate = d / _EXE
        if candidate.is_file():
            yield str(candidate)


def _search() -> str | None:
    """The first ffmpeg that starts (a package manager's shim swapped for its target)."""
    global _unusable
    first_refusal = None
    seen = set()
    for found in _candidates():
        path = _real_executable(found)
        if path in seen:
            continue
        seen.add(path)
        reason = _wont_start(path)
        if not reason:
            _unusable = None
            return path
        first_refusal = first_refusal or {"path": path, "reason": reason}
    _unusable = first_refusal
    return None


def unusable() -> dict[str, str] | None:
    """The ffmpeg that was found but won't start, and why, while none does."""
    return _unusable


def _wont_start(path: str) -> str | None:
    """Why this ffmpeg won't start (`ffmpeg -version`), or None when it does.

    Asked once per file and version. A start that takes too long (a virus scan of
    a new exe) isn't held against it: only a refusal to run is.
    """
    try:
        st = os.stat(path)
    except OSError as exc:
        return exc.strerror or str(exc)
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _start_checked:
        try:
            done = subprocess.run([path, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                  text=True, encoding="utf-8", errors="replace", timeout=FFMPEG_START_TIMEOUT_SECS,
                                  **_no_window())
            reason = None if done.returncode == 0 else _exit_reason(done.returncode, done.stderr)
        except subprocess.TimeoutExpired:
            reason = None
        except OSError as exc:
            reason = exc.strerror or str(exc)
        if reason:
            log.warning(f"ffmpeg at {path} won't start: {reason}")
        _start_checked[key] = reason
    return _start_checked[key]


def _exit_reason(code: int, stderr: str) -> str:
    """What it printed (its last line: the loader's or ffmpeg's own error), else its exit code."""
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    if lines:
        return lines[-1][:300]
    if code < 0:
        return f"stopped by signal {-code}"
    # Windows' NTSTATUS codes read as hex: 0xC0000135 = a DLL it needs is missing
    return f"exit code {code:#010x}" if code > 0xFFFF else f"exit code {code}"


def _real_executable(path: str) -> str:
    r"""The ffmpeg a package manager's shim starts, when `path` is such a shim (Windows).

    Scoop puts `<name>.shim` next to its shim, with a line `path = "C:\...\ffmpeg.exe"`;
    Chocolatey's shims (shimgen, in <ChocolateyInstall>\bin) name their target when
    asked with `--shimgen-help`. Anything else, or a target that isn't there, is
    returned as it is.
    """
    if os.name != "nt":
        return path
    shim = Path(path)
    spec = shim.with_suffix(".shim")
    if spec.is_file():
        try:
            m = re.search(r'^\s*path\s*=\s*"?([^"\r\n]+?)"?\s*$',
                          spec.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
        except OSError:
            m = None
        if m and Path(m.group(1)).is_file():
            return m.group(1)
    if shim.parent.name.lower() == "bin" and "chocolatey" in shim.parent.parent.name.lower():
        try:
            out = subprocess.run([path, "--shimgen-help"], capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=FFMPEG_PROBE_TIMEOUT_SECS, **_no_window()).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        m = re.search(r"Target:\s*'([^']+)'", out or "")
        if m and Path(m.group(1)).is_file():
            return m.group(1)
    return path


def _put_on_path(ffmpeg: str) -> None:
    """Make an ffmpeg found off-PATH visible to everything in this process.

    yt-dlp honours its ffmpeg_location option for postprocessing but not for
    its ffmpeg-based downloader (trimming, some HLS streams), which only ever
    looks on PATH.
    """
    folder = str(Path(ffmpeg).parent)
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if folder not in parts:
        os.environ["PATH"] = os.pathsep.join([folder, *parts])


def find_ffmpeg(refresh: bool = False) -> str | None:
    """Absolute path of the ffmpeg executable, or None when it isn't installed.

    A hit is cached for as long as the file exists; a miss is re-probed at
    most every FFMPEG_RECHECK_SECS so installing ffmpeg is picked up live
    without hitting the disk on every status poll.
    """
    global _cached, _last_miss
    with _lock:
        if not refresh:
            if _cached and os.path.isfile(_cached):
                return _cached
            if _last_miss and time.monotonic() - _last_miss < FFMPEG_RECHECK_SECS:
                return None
        _cached = _search()
        _last_miss = 0.0 if _cached else time.monotonic()
        if _cached:
            _put_on_path(_cached)
        return _cached


_encoders_cache: dict[tuple[str, float], frozenset[str] | None] = {}


def encoders(ffmpeg: str) -> frozenset[str] | None:
    """The encoders this ffmpeg build has (`ffmpeg -encoders`), or None when it
    couldn't be asked. Kept per file and version (GET FFMPEG swaps the file).
    Distributions build without some: Fedora's ffmpeg-free has no libx264."""
    try:
        key = (ffmpeg, os.path.getmtime(ffmpeg))
    except OSError:
        return None
    if key not in _encoders_cache:
        try:
            # UTF-8 whatever the system's code page (cp932 failed to decode: #133)
            out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=FFMPEG_PROBE_TIMEOUT_SECS,
                                 **_no_window()).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        # " V....D libx264    libx264 H.264 / AVC …": flags, then the name
        names = {parts[1] for parts in (line.split() for line in out.splitlines())
                 if len(parts) >= 2 and len(parts[0]) == 6 and parts[0][0] in "VAS" and parts[1] != "="}
        _encoders_cache[key] = frozenset(names) or None
    return _encoders_cache[key]


def _no_window() -> dict:
    """No console window flashing up for the probe on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
