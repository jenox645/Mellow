import importlib.util as _iu
import os as _os
import platform as _platform

from PyInstaller.utils.hooks import copy_metadata

_is_windows = _platform.system() == "Windows"
_is_linux   = _platform.system() == "Linux"
_has_tkinter = _iu.find_spec("tkinter") is not None
# build_setup.py --tauri: the backend for the desktop shell (src-tauri/), whose
# window has its own dialogs and reads the clipboard (mellow/desktop.py), so Tk
# and its Tcl/Tk data stay out (~6 MB, and ~45 ms and ~6 MB of memory at start)
_for_shell = _os.environ.get("MELLOW_BUILD_SHELL") == "tauri"
_with_tk = _has_tkinter and not _for_shell

# The repository root (this file is in packaging/): every path below is
# absolute, so the build doesn't depend on the folder it's started from
ROOT = _os.path.dirname(SPECPATH)

_icon = _os.path.join(ROOT, "assets", "mellow.ico") if _is_windows else None


def _version_only_metadata(dist):
    """A package's dist-info with only METADATA's headers. ytdlp_update.bundled_version() reads
    yt-dlp's version through importlib.metadata, which needs nothing else; the whole folder is
    330 KB (RECORD, and a 180 KB long description in METADATA)."""
    out = []
    for src, dest in copy_metadata(dist):
        folder = _os.path.join(workpath, "metadata", _os.path.basename(src))
        _os.makedirs(folder, exist_ok=True)
        with open(_os.path.join(src, "METADATA"), encoding="utf-8") as f:
            headers = f.read().split("\n\n", 1)[0]
        with open(_os.path.join(folder, "METADATA"), "w", encoding="utf-8") as f:
            f.write(headers + "\n")
        out.append((folder, dest))
    return out


block_cipher = None

a = Analysis(
    [_os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    # The mellow package is found by following main.py's imports. yt-dlp's
    # metadata tells ytdlp_update which version is bundled (a newer download
    # in ~/.mellow_dlp_ytdlp.zip runs instead).
    datas=[
        (_os.path.join(ROOT, "static"), "static"),
        (_os.path.join(ROOT, "CHANGELOG.md"), "."),   # What's new (mellow/changelog.py)
        *(_ytdlp_metadata := _version_only_metadata("yt-dlp")),
    ],
    hiddenimports=[
        "yt_dlp",
        "yt_dlp.utils",
        "yt_dlp.extractor",
        "flask",
        "werkzeug",
        "flaskwebgui",
        "jinja2",
        "markupsafe",
        "click",
        "itsdangerous",
        "duckdb",
        "mutagen",
        # Loaded by name on first use (mellow/lazy.py): PyInstaller sees no import of them
        "mellow.downloader",
        "mellow.lyrics",
        "mellow.playlist_file",
    ] + (["tkinter", "tkinter.filedialog"] if _with_tk else []),
    hookspath=[],
    runtime_hooks=[],
    # Only development and interactive tools import these, lazily, on paths the app never runs:
    # setuptools and packaging come with PyInstaller's own setuptools hook (~1.1 MB compressed);
    # pdb with click.testing (Flask's test client), pydoc and pydoc_data with pdb, help() and
    # Werkzeug's debugger; readline and curses with interactive shells (and libreadline, libtinfo)
    excludes=["matplotlib", "numpy", "pandas", "pywebview", "pythonnet",
              "setuptools", "pkg_resources", "distutils", "packaging",
              "pdb", "bdb", "pydoc", "pydoc_data", "_pyrepl", "readline", "curses", "_curses"]
             + ([] if _with_tk else ["tkinter", "_tkinter"]),
    cipher=block_cipher,
    noarchive=False,
)

# PyInstaller also collects the rest of yt-dlp's dist-info by itself (it sees ytdlp_update's
# importlib.metadata.version("yt-dlp")): RECORD alone is 90-150 KB. Only the METADATA above (and the
# licence, in its own folder) stays
_ytdlp_dist_info = {dest for _src, dest in _ytdlp_metadata}
a.datas = [entry for entry in a.datas
           if _os.path.dirname(entry[0]).replace("\\", "/") not in _ytdlp_dist_info
           or _os.path.basename(entry[0]) == "METADATA"]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Two builds of the same app:
# - one file (dist/MellowDLP[.exe]): the portable exe and the Linux binary.
#   It unpacks itself to a temp folder at every start, which an antivirus
#   then scans again: seconds on a laptop.
# - one folder (dist/MellowDLP-app/): what the Windows installer installs and
#   the AppImage carries. Nothing to unpack, so it starts at once.
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="MellowDLP",
    debug=False,
    bootloader_ignore_signals=True,
    strip=_is_linux,
    # Never UPX: packed exes are flagged by antivirus. (upx=True did nothing in the release builds:
    # PyInstaller disables it on Linux, and the Windows runner has no UPX; a developer's would)
    upx=False,
    runtime_tmpdir=None,
    console=False,
    icon=_icon,
)

exe_dir = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MellowDLP",
    debug=False,
    bootloader_ignore_signals=True,
    strip=_is_linux,
    upx=False,
    console=False,
    icon=_icon,
)

app_dir = COLLECT(
    exe_dir,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=_is_linux,
    upx=False,
    name="MellowDLP-app",
)
