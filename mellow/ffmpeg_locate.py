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
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import load_config
from .constants import FFMPEG_PROBE_TIMEOUT_SECS, FFMPEG_RECHECK_SECS

_EXE = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
# Where GET FFMPEG puts ffmpeg and ffprobe (ffmpeg_install.py)
MANAGED_DIR = Path.home() / ".mellow_dlp_ffmpeg"

_lock = threading.Lock()
_cached: str | None = None
_last_miss: float = 0.0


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


def _search() -> str | None:
    override = str(load_config().get("ffmpeg_location") or "").strip()
    if override:
        p = Path(override)
        if p.is_dir():
            p = p / _EXE
        if p.is_file():
            return str(p)
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    for d in _candidate_dirs():
        candidate = d / _EXE
        if candidate.is_file():
            return str(candidate)
    return None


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
            out = subprocess.run([path, "--shimgen-help"], capture_output=True, text=True,
                                 timeout=FFMPEG_PROBE_TIMEOUT_SECS, **_no_window()).stdout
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
        found = _search()
        _cached = _real_executable(found) if found else None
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
            out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                                 timeout=FFMPEG_PROBE_TIMEOUT_SECS, **_no_window()).stdout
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
