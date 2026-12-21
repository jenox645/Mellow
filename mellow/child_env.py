"""The environment MellowDLP's child processes get in a packaged Linux build.

PyInstaller's bootloader starts the app with LD_LIBRARY_PATH pointing at the
app's own libraries (the person's own value, if any, kept as
LD_LIBRARY_PATH_ORIG), and every program the app starts inherits it. The
system's ffmpeg then loaded the app's libstdc++, built on an older Ubuntu, and
on any newer distribution didn't start ("version `GLIBCXX_3.4.32' not found"):
MellowDLP 2.17.0 said ffmpeg was missing where it was fine. The file manager,
the players and the browser are started the same way. yt-dlp's own Popen undoes
it for the processes yt-dlp starts, only.

main.py undoes it once for the whole app, before anything is started. The app
itself keeps its libraries: the loader read the variable when the process
started and doesn't look at it again.
"""
from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping


def restore_library_path(env: MutableMapping[str, str] | None = None) -> None:
    """Put LD_LIBRARY_PATH back to what it was before the bootloader. Doing it
    twice changes nothing; a value the person set themselves stays."""
    env = os.environ if env is None else env
    own_folder = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or not own_folder:
        return
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif env.get("LD_LIBRARY_PATH") == own_folder:
        del env["LD_LIBRARY_PATH"]
