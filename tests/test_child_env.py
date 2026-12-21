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
    child_env.restore_library_path(env)
    assert env == {**after, "HOME": "/home/u"}
    child_env.restore_library_path(env)     # again: the updater's helper does
    assert env == {**after, "HOME": "/home/u"}


def test_from_source_the_environment_is_left_alone():
    env = {"LD_LIBRARY_PATH": OWN, "LD_LIBRARY_PATH_ORIG": "/x"}
    child_env.restore_library_path(env)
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


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="LD_LIBRARY_PATH is the Linux loader's")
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
    child_env.restore_library_path()
    assert ffmpeg_locate._wont_start(str(ffmpeg)) is None
