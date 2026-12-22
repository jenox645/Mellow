"""The environment MellowDLP's child processes get in a packaged Linux build.

Two launchers change it before the app runs, for the app's own sake, and every
program the app starts inherits it:

- PyInstaller's bootloader points LD_LIBRARY_PATH at the app's own libraries (the
  value before it, if any, kept as LD_LIBRARY_PATH_ORIG). The system's ffmpeg then
  loaded the app's libstdc++, built on an older Ubuntu, and on any newer
  distribution didn't start ("version `GLIBCXX_3.4.32' not found"): MellowDLP
  2.17.0 said ffmpeg was missing where it was fine.
- The Tauri AppImage's AppRun puts the AppImage's folders into LD_LIBRARY_PATH (so
  the value "before" is no better), PATH, PYTHONHOME, GIO_MODULE_DIR, GTK_PATH,
  GST_PLUGIN_PATH_1_0 and more. The system's `gio` (what xdg-open runs on GNOME)
  crashed on the AppImage's older GLib, and no Python program started.

yt-dlp's own Popen undoes the first for the processes yt-dlp starts, only.
main.py undoes both once for the whole app, before anything is started. The app
itself keeps its libraries: the loader read the variable when the process started
and doesn't look at it again. The shell's window, another process, keeps its own.
"""
from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping

# They say where the AppImage is (app_update reads APPIMAGE); no program loads from them
_KEEP = ("APPDIR", "APPIMAGE", "ARGV0", "PWD", "OLDPWD")


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def restore(env: MutableMapping[str, str] | None = None) -> None:
    """Take the app's own folders out of the environment. Doing it twice changes
    nothing; what the person set themselves stays."""
    env = os.environ if env is None else env
    own_folder = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or not own_folder:
        return
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif env.get("LD_LIBRARY_PATH") == own_folder:
        del env["LD_LIBRARY_PATH"]

    # AppRun writes its folders with links resolved, APPDIR as it was given (a linked TMPDIR).
    # An APPDIR this app isn't in is somebody else's: it could be any folder, even the home
    appdir = env.get("APPDIR", "").rstrip("/")
    real = os.path.realpath(appdir)
    if not appdir.startswith("/") or not _inside(os.path.realpath(own_folder), real):
        return
    for name, value in list(env.items()):
        if name in _KEEP or (appdir not in value and real not in value):
            continue
        entries = value.split(":")
        # The app's own folder is inside the AppImage too: what PyInstaller's hooks
        # point there is for this process (TCL_LIBRARY: the file dialogs)
        kept = [e for e in entries if not (_inside(e, appdir) or _inside(e, real)) or _inside(e, own_folder)]
        if len(kept) == len(entries):
            continue
        kept = [e for e in kept if e]   # AppRun's trailing ":" would mean the current folder
        if kept:
            env[name] = ":".join(kept)
        else:
            del env[name]
