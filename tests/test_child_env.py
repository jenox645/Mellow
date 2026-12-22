"""Programs a packaged Linux MellowDLP starts get the system's libraries, not the app's.

2.17.0's Linux binary, run on Ubuntu 24.04, reported a working /usr/bin/ffmpeg as one that
won't start: it inherited PyInstaller's LD_LIBRARY_PATH and loaded the app's older libstdc++.
"""
import os
import subprocess
import sys

import pytest

import main
from mellow import app_update, child_env, ffmpeg_locate

OWN = "/tmp/_MEI000003abc"
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="an AppImage and the loader's paths are Linux's")


@pytest.fixture
def packaged(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", OWN, raising=False)


@pytest.mark.parametrize("before, after", [
    ({"LD_LIBRARY_PATH": OWN}, {}),
    ({"LD_LIBRARY_PATH": OWN, "LD_LIBRARY_PATH_ORIG": "/opt/cuda/lib"}, {"LD_LIBRARY_PATH": "/opt/cuda/lib"}),
    ({"LD_LIBRARY_PATH": "/opt/cuda/lib"}, {"LD_LIBRARY_PATH": "/opt/cuda/lib"}),
    ({}, {}),
])
def test_the_library_path_is_put_back(packaged, before, after):
    env = {**before, "HOME": "/home/u"}
    child_env.restore(env)
    assert env == {**after, "HOME": "/home/u"}
    child_env.restore(env)     # again: the updater's helper does
    assert env == {**after, "HOME": "/home/u"}


@linux
def test_the_appimages_folders_are_taken_out(monkeypatch):
    """What 2.17.0's Tauri AppImage really sets (its AppRun, run with the shell swapped for `export -p`)."""
    at = "/tmp/.mount_MellowX1"
    own = at + "/usr/lib/MellowDLP/backend/_internal"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", own, raising=False)
    env = {
        "APPDIR": at, "APPIMAGE": "/home/u/MellowDLP.AppImage", "PWD": at + "/usr", "HOME": "/home/u",
        "LD_LIBRARY_PATH": f"{own}:{at}/usr/lib/:{at}/lib64/:",
        "LD_LIBRARY_PATH_ORIG": f"{at}/usr/lib/:{at}/usr/lib/x86_64-linux-gnu/:{at}/lib64/:/opt/cuda/lib",
        "PATH": f"{at}/usr/bin/:{at}/sbin/:/usr/bin:/bin",
        "PYTHONHOME": at + "/usr/",
        "PYTHONPATH": at + "/usr/share/pyshared/:",
        "GIO_MODULE_DIR": at + "//usr/lib/gio/modules",
        "GTK_DATA_PREFIX": at,
        "XDG_DATA_DIRS": f"{at}/usr/share/:/usr/local/share:/usr/share",
        "TCL_LIBRARY": own + "/_tcl_data",
        "PROJECTS": at + "2/mine:",
    }
    after = {
        "APPDIR": at, "APPIMAGE": "/home/u/MellowDLP.AppImage", "PWD": at + "/usr", "HOME": "/home/u",
        "LD_LIBRARY_PATH": "/opt/cuda/lib",
        "PATH": "/usr/bin:/bin",
        "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
        "TCL_LIBRARY": own + "/_tcl_data",
        "PROJECTS": at + "2/mine:",
    }
    child_env.restore(env)
    assert env == after
    child_env.restore(env)
    assert env == after


@linux
def test_an_appimage_mounted_under_a_linked_folder(tmp_path, monkeypatch):
    """TMPDIR a link: AppRun writes the real path into its variables, APPDIR keeps the link's."""
    mount = tmp_path / "real" / ".mount_Mellow"
    own = mount / "usr/lib/MellowDLP/backend/_internal"
    own.mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "real")
    at = f"{link}/.mount_Mellow"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(own), raising=False)
    env = {"APPDIR": at, "PYTHONHOME": f"{mount}/usr/", "LD_LIBRARY_PATH": str(own), "GTK_PATH": f"{at}/usr/lib/gtk",
           "PATH": f"{mount}/usr/bin:/usr/bin"}
    child_env.restore(env)
    assert env == {"APPDIR": at, "PATH": "/usr/bin"}


@pytest.mark.parametrize("appdir", ["/home/u", "/usr", "/"])
def test_an_appdir_the_app_isnt_in_is_somebody_elses(packaged, appdir):
    env = {"APPDIR": appdir, "HOME": "/home/u", "PATH": "/home/u/.local/bin:/usr/bin", "XAUTHORITY": "/home/u/.Xauthority"}
    before = dict(env)
    child_env.restore(env)
    assert env == before


def test_from_source_the_environment_is_left_alone():
    env = {"LD_LIBRARY_PATH": OWN, "LD_LIBRARY_PATH_ORIG": "/x"}
    child_env.restore(env)
    assert env == {"LD_LIBRARY_PATH": OWN, "LD_LIBRARY_PATH_ORIG": "/x"}


def test_the_app_restores_it_before_anything_else(packaged, monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", OWN)
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    seen = []

    def first_step():
        seen.append(os.environ.get("LD_LIBRARY_PATH"))
        raise SystemExit
    monkeypatch.setattr(main.applog, "setup", first_step)
    with pytest.raises(SystemExit):
        main.main()
    assert seen == [None]


def test_the_updaters_helper_keeps_the_persons_own_path(packaged, monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/cuda/lib")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    assert app_update._relaunch_env()["LD_LIBRARY_PATH"] == "/opt/cuda/lib"


@linux
def test_an_ffmpeg_the_apps_own_library_breaks_starts(tmp_path, packaged, monkeypatch):
    """The real loader: a libc.so.6 that is none, in the app's folder, breaks any program."""
    own = tmp_path / "_internal"
    own.mkdir()
    (own / "libc.so.6").write_bytes(b"not a library")
    monkeypatch.setattr(sys, "_MEIPASS", str(own), raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", str(own))
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    ffmpeg = tmp_path / "ffmpeg"
    ffmpeg.write_text("#!/bin/sh\nexit 0\n")
    ffmpeg.chmod(0o755)
    assert subprocess.run([str(ffmpeg)], capture_output=True).returncode != 0   # precondition
    child_env.restore()
    assert ffmpeg_locate._wont_start(str(ffmpeg)) is None
