"""An ffmpeg that is there but won't start is passed over, and the app says why (#128).

A distribution upgrade can leave the ffmpeg on PATH unable to start (RPM Fusion's
ffmpeg after a Fedora upgrade: `error while loading shared libraries:
libavdevice.so.60`; on Windows a missing DLL). It was reported as found: Config
said "Found", GET FFMPEG was hidden, the Feed asked for formats only a merge can
join, and every merge, conversion and clip then failed with yt-dlp's "ffmpeg not
found" after the download.
"""
import os
import shutil
import subprocess
from unittest.mock import patch

import pytest

from mellow import ffmpeg_locate

posix = pytest.mark.skipif(os.name == "nt", reason="shell-script stand-ins")
REAL = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not REAL, reason="needs ffmpeg")

BROKEN = ("#!/bin/sh\n"
          "echo 'ffmpeg: error while loading shared libraries: libavdevice.so.60: "
          "cannot open shared object file: No such file or directory' >&2\n"
          "exit 127\n")


def _script(folder, text, name="ffmpeg"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def _only_on_path(*folders):
    return patch.dict(os.environ, {"PATH": os.pathsep.join(str(f) for f in folders)})


@posix
def test_an_ffmpeg_that_wont_start_says_why(tmp_path):
    broken = _script(tmp_path / "bin", BROKEN)
    reason = ffmpeg_locate._wont_start(str(broken))
    assert "libavdevice.so.60" in reason


@posix
@needs_ffmpeg
def test_one_that_starts_has_no_reason(tmp_path):
    assert ffmpeg_locate._wont_start(REAL) is None


@posix
def test_a_file_that_isnt_a_program_wont_start(tmp_path):
    junk = tmp_path / "ffmpeg"
    junk.write_bytes(b"\x00\x01not a program")
    junk.chmod(0o755)
    assert ffmpeg_locate._wont_start(str(junk))


@posix
def test_a_slow_start_is_not_a_refusal(tmp_path):
    """A first start held up (Windows Defender scanning a new exe) is not proof it's
    broken: it's kept, rather than turning a working ffmpeg into a missing one."""
    slow = _script(tmp_path / "bin", "#!/bin/sh\nexit 0\n")
    with patch("mellow.ffmpeg_locate.subprocess.run",
               side_effect=subprocess.TimeoutExpired([str(slow)], 1)):
        assert ffmpeg_locate._wont_start(str(slow)) is None


@posix
@needs_ffmpeg
def test_a_broken_ffmpeg_on_path_is_passed_over_for_the_next_one(tmp_path):
    """The PATH one won't start; the one GET FFMPEG installed (further down the
    search) is used instead."""
    _script(tmp_path / "bin", BROKEN)
    managed = tmp_path / "managed"
    managed.mkdir()
    (managed / "ffmpeg").symlink_to(REAL)
    with _only_on_path(tmp_path / "bin"), patch("mellow.ffmpeg_locate.MANAGED_DIR", managed), \
            patch("mellow.ffmpeg_locate._candidate_dirs", return_value=[managed]):
        assert ffmpeg_locate.find_ffmpeg(refresh=True) == str(managed / "ffmpeg")
        assert ffmpeg_locate.unusable() is None, "nothing to report while one works"


@posix
def test_when_none_starts_ffmpeg_is_missing_and_the_reason_is_kept(tmp_path):
    broken = _script(tmp_path / "bin", BROKEN)
    with _only_on_path(tmp_path / "bin"), patch("mellow.ffmpeg_locate._candidate_dirs", return_value=[]):
        assert ffmpeg_locate.find_ffmpeg(refresh=True) is None
        gone = ffmpeg_locate.unusable()
    assert gone["path"] == str(broken)
    assert "libavdevice.so.60" in gone["reason"]


@posix
def test_the_config_override_is_checked_too(tmp_path):
    broken = _script(tmp_path / "mine", BROKEN)
    with _only_on_path(tmp_path / "empty"), patch("mellow.ffmpeg_locate._candidate_dirs", return_value=[]), \
            patch("mellow.ffmpeg_locate.load_config", return_value={"ffmpeg_location": str(broken)}):
        assert ffmpeg_locate.find_ffmpeg(refresh=True) is None
        assert ffmpeg_locate.unusable()["path"] == str(broken)


@posix
@needs_ffmpeg
def test_each_file_is_asked_once(tmp_path):
    """`-version` runs once per file and version, not at every status poll."""
    with patch("mellow.ffmpeg_locate.subprocess.run", wraps=subprocess.run) as run:
        ffmpeg_locate._wont_start(REAL)
        ffmpeg_locate._wont_start(REAL)
    assert run.call_count <= 1


@posix
def test_system_reports_the_one_that_wont_start(client, tmp_path):
    """Config's FFmpeg row says which ffmpeg won't start and why, and offers GET FFMPEG."""
    broken = _script(tmp_path / "bin", BROKEN)
    with _only_on_path(tmp_path / "bin"), patch("mellow.ffmpeg_locate._candidate_dirs", return_value=[]):
        ffmpeg_locate.find_ffmpeg(refresh=True)
        body = client.get("/api/system").get_json()
    assert body["ffmpeg"] is False
    assert body["ffmpeg_unusable"]["path"] == str(broken)
    assert "libavdevice.so.60" in body["ffmpeg_unusable"]["reason"]


@posix
@needs_ffmpeg
def test_a_download_with_only_a_broken_ffmpeg_takes_the_no_ffmpeg_route(tmp_path):
    """No merged formats are asked for (they'd fail at the merge, after the
    download), and the job says ffmpeg is missing (offering GET FFMPEG)."""
    from mellow import downloader
    _script(tmp_path / "bin", BROKEN)
    with _only_on_path(tmp_path / "bin"), patch("mellow.ffmpeg_locate._candidate_dirs", return_value=[]):
        ffmpeg = ffmpeg_locate.find_ffmpeg(refresh=True)
        ydl_opts, warning = downloader._build_ydl_opts(
            "https://example.com/v", tmp_path, {"mode": "video", "quality": "1080p"}, ffmpeg=ffmpeg,
            want_audio=False, embed_thumb=False, warn=lambda *a: None)
    assert "+" not in ydl_opts["format"]
    assert "ffmpeg_location" not in ydl_opts
