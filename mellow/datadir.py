"""The owner-only data folder.

Linux: $XDG_DATA_HOME/mellowdlp (~/.local/share/mellowdlp), Windows:
%LOCALAPPDATA%\\MellowDLP, macOS: ~/Library/Application Support/MellowDLP.
Today it holds only what no other account may read (session.py's instance
file and launch pages); the other per-user files still live in the home
folder. `cache_dir()` is the matching cache folder (thumbnails).
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
import time
from pathlib import Path

from .constants import FILE_SWAP_WAITS


def data_dir(environ: dict | None = None) -> Path:
    """This account's data folder (`environ`: another process's environment,
    e.g. the throwaway home a build check starts the app with)."""
    env = os.environ if environ is None else environ
    home = Path(env.get("USERPROFILE" if os.name == "nt" else "HOME") or Path.home())
    if os.name == "nt":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "MellowDLP"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "MellowDLP"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "mellowdlp"


def cache_dir(environ: dict | None = None) -> Path:
    """This account's cache folder: what can be made again (the vault's
    thumbnails for files it can't put a sidecar next to). Linux:
    $XDG_CACHE_HOME/mellowdlp (~/.cache/mellowdlp), Windows:
    %LOCALAPPDATA%\\MellowDLP\\Cache, macOS: ~/Library/Caches/MellowDLP."""
    env = os.environ if environ is None else environ
    home = Path(env.get("USERPROFILE" if os.name == "nt" else "HOME") or Path.home())
    if os.name == "nt":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "MellowDLP" / "Cache"
    if sys.platform == "darwin":
        return home / "Library" / "Caches" / "MellowDLP"
    return Path(env.get("XDG_CACHE_HOME") or home / ".cache") / "mellowdlp"


def ensure_private() -> Path:
    """The data folder, created if needed and readable by this account only.

    Windows: %LOCALAPPDATA% is already private to the account. Elsewhere the
    folder is made 0700; one owned by another account is refused.
    """
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        st = folder.stat()
        if st.st_uid != os.geteuid():
            raise PermissionError(f"{folder} belongs to another account")
        if stat.S_IMODE(st.st_mode) != 0o700:
            folder.chmod(0o700)
    return folder


def swap_in(tmp: str, path: Path) -> None:
    """os.replace, with patience on Windows: an antivirus scan, the search index or a backup
    program can hold the old file for a moment ("Access is denied"), and the save was lost."""
    for wait in FILE_SWAP_WAITS if sys.platform == "win32" else ():
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, path)


def write_private(path: Path, text: str) -> None:
    """Replace `path` with `text`, whole, readable by this account only (mkstemp: 0600)."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        swap_in(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
