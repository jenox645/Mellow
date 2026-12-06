"""The JavaScript engine yt-dlp solves YouTube's player challenges with.

YouTube hides its stream links behind a puzzle written in JavaScript (the
"n" and signature challenges). yt-dlp solves it by running yt-dlp-ejs'
solver scripts in a JavaScript engine it finds on the computer. Left alone,
yt-dlp only looks for Deno, so a computer with Node (or Bun, or QuickJS) got
no solving at all: fewer formats, or none. Every yt-dlp call MellowDLP makes
enables all four (``ytdlp_opts``, through ``downloader._apply_network_opts``)
and yt-dlp takes the one it finds, in its own order. ``found()`` names that
one for Config and the log.

yt-dlp looks for each engine by its bare name on PATH. A desktop launcher
(GNOME, KDE, the macOS Finder) starts the app without the shell's PATH, where
nvm, Volta, fnm and Deno's and Bun's installers add their folders (~/.bashrc,
~/.zshrc), and a macOS app's PATH has no /opt/homebrew/bin: such an engine
was never found. One that isn't on PATH is looked for in those folders and
handed to yt-dlp by its path.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path

from .constants import JS_RUNTIME_RECHECK_SECS

log = logging.getLogger(__name__)

# yt-dlp's names, in the order yt-dlp prefers them when several are installed
ENGINES: tuple[str, ...] = ("deno", "node", "quickjs", "bun")
# The program each one is (yt-dlp's own names for them)
_PROGRAMS = {"deno": "deno", "node": "node", "quickjs": "qjs", "bun": "bun"}
_EXE = ".exe" if os.name == "nt" else ""
# Folders package managers put programs in, off a desktop app's PATH
_SHARED_DIRS: tuple[str, ...] = () if os.name == "nt" else (
    "~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/snap/bin")

_lock = threading.Lock()
_cache: tuple[float, dict | None] | None = None


def ytdlp_opts() -> dict:
    """yt-dlp's ``js_runtimes`` option: every engine, each looked up on PATH
    by yt-dlp, or given by its path when its installer put it elsewhere
    (``installed_off_path``). A new dict each time (yt-dlp edits the one it's
    given)."""
    opts: dict = {}
    for name in ENGINES:
        path = installed_off_path(name)
        opts[name] = {"path": path} if path else {}
    return opts


def installed_off_path(name: str) -> str | None:
    """The engine's program in its installer's folder, when it isn't on PATH
    (None when it is: yt-dlp finds it there itself, or isn't anywhere)."""
    program = _PROGRAMS[name] + _EXE
    if shutil.which(program):
        return None
    for folder in _install_dirs(name):
        exe = folder / program
        if exe.is_file() and os.access(exe, os.X_OK):
            return str(exe)
    return None


def _install_dirs(name: str) -> list[Path]:
    home = Path.home()
    if name == "deno":
        own = [home / ".deno" / "bin"]
    elif name == "bun":
        own = [home / ".bun" / "bin"]
    elif name == "node":
        own = [*_newest_first(home / ".nvm" / "versions" / "node", "bin"),       # nvm
               home / ".volta" / "bin",
               home / ".local" / "share" / "fnm" / "aliases" / "default" / "bin",
               home / ".fnm" / "aliases" / "default" / "bin"]
        if os.name == "nt":
            own += [*_newest_first(Path(os.environ.get("APPDATA", home)) / "nvm"),  # nvm-windows
                    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs"]
    else:
        own = []
    return own + [Path(os.path.expanduser(d)) for d in _SHARED_DIRS]


def _newest_first(versions: Path, *inner: str) -> list[Path]:
    """Version folders (v22.11.0, v9.11.2…) newest first, by number."""
    def number(p: Path) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", p.name)[:3])
    try:
        found = [p for p in versions.iterdir() if p.is_dir() and re.match(r"v?\d", p.name)]
    except OSError:
        return []
    return [p.joinpath(*inner) for p in sorted(found, key=number, reverse=True)]


def found(refresh: bool = False) -> dict | None:
    """The engine yt-dlp will use: ``{name, version, path, supported}``.

    ``supported`` is False when the only engine found is older than yt-dlp
    accepts (Node before 22, Deno before 2.3…): yt-dlp then has none. None
    when nothing is installed. Looked up again after JS_RUNTIME_RECHECK_SECS
    (each lookup runs the engines' ``--version``; /api/system asks often).
    """
    global _cache
    with _lock:
        if not refresh and _cache and time.monotonic() - _cache[0] < JS_RUNTIME_RECHECK_SECS:
            return _cache[1]
    result = _look()
    with _lock:
        _cache = (time.monotonic(), result)
    return result


def _look() -> dict | None:
    try:
        from yt_dlp.globals import supported_js_runtimes
        classes = supported_js_runtimes.value
    except Exception as exc:          # an older yt-dlp: no engines at all
        log.debug(f"yt-dlp has no JavaScript runtimes ({exc})")
        return None
    too_old = None
    for name in ENGINES:
        cls = classes.get(name)
        try:
            # The path yt-dlp is handed (ytdlp_opts), so Config says the same
            info = cls(path=installed_off_path(name)).info if cls else None
        except Exception as exc:
            log.debug(f"looking for {name} failed: {exc}")
            info = None
        if not info:
            continue
        engine = {"name": info.name, "version": info.version, "path": info.path,
                  "supported": bool(info.supported)}
        if engine["supported"]:
            return engine
        too_old = too_old or engine
    return too_old


def log_found() -> None:
    """Names the engine in the log (main.py, in the background: it runs them)."""
    engine = found()
    (log.info if engine and engine["supported"] else log.warning)(describe(engine))


def describe(engine: dict | None) -> str:
    """One line for the log."""
    if not engine:
        return "no JavaScript runtime found (Deno, Node, QuickJS or Bun): YouTube may offer fewer formats"
    if not engine["supported"]:
        return f"{engine['name']} {engine['version']} is too old for yt-dlp: YouTube may offer fewer formats"
    return f"JavaScript runtime: {engine['name']} {engine['version']} ({engine['path']})"
