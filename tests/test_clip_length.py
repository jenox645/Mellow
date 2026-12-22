"""A clip or chapter comes out as long as asked (downloader._ClipLengthPP).

When ffmpeg's input ends early and every reconnect fails, ffmpeg still exits 0 with
what it had: a 2.5 s "complete" clip of 0:05–0:35. These run the check on real files.
"""
from __future__ import annotations

import functools
import http.server
import shutil
import subprocess
import threading

import pytest
import yt_dlp

from mellow import downloader, errors

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not (FFMPEG and shutil.which("ffprobe")), reason="needs ffmpeg and ffprobe")


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _media(path, secs: float) -> str:
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=64x48:rate=10:duration={secs}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return str(path)


def _check(path: str, **section):
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
        info = {"filepath": path, "__real_download": True, "duration": 30, downloader.FULL_DURATION_FIELD: 40, **section}
        return downloader._ClipLengthPP(ydl).run(info)


def test_a_clip_shorter_than_asked_is_an_error_and_is_not_kept(tmp_path):
    clip = _media(tmp_path / "Video.mp4", 2.5)
    with pytest.raises(yt_dlp.utils.PostProcessingError, match=r"clip came out short: 2\.5 s of 30\.0 s"):
        _check(clip, section_start=5, section_end=35)
    assert not (tmp_path / "Video.mp4").exists()


def test_a_whole_clip_and_one_within_the_margin_pass(tmp_path):
    whole = _media(tmp_path / "whole.mp4", 30)
    assert _check(whole, section_start=5, section_end=35)[1]["filepath"] == whole
    # A cut at the keyframe before, or ffmpeg's rounding: a second or so either way
    near = _media(tmp_path / "near.mp4", 28.5)
    assert _check(near, section_start=5, section_end=35)
    assert (tmp_path / "near.mp4").exists()


def test_without_the_videos_length_or_a_section_nothing_is_judged(tmp_path):
    clip = _media(tmp_path / "Video.mp4", 2)
    # The site didn't say how long the video is: 2 s may be all there is
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        assert downloader._ClipLengthPP(ydl).run({"filepath": clip, "__real_download": True, "section_start": 0, "section_end": 30,
                                                  downloader.FULL_DURATION_FIELD: None})
        # Not a clip: a whole video is never compared with anything
        assert downloader._ClipLengthPP(ydl).run({"filepath": clip, "__real_download": True, "duration": 40,
                                                  downloader.FULL_DURATION_FIELD: 40})
    assert (tmp_path / "Video.mp4").exists()


def test_the_video_length_is_noted_before_yt_dlp_splits_it():
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        _, info = downloader._FullDurationPP(ydl).run({"duration": 612.5})
    assert info[downloader.FULL_DURATION_FIELD] == 612.5


def test_the_error_is_explained():
    got = errors.explain("ERROR: Postprocessing: The clip came out short: 2.5 s of 30.0 s (its connection dropped)")
    assert got["code"] == "clip_short" and "RETRY" in got["hint"]


def test_the_exact_cut_runs_ffmpeg_with_the_faster_settings(tmp_path):
    """The option has to reach the ffmpeg that cuts: x264 writes its settings into the file."""
    _media(tmp_path / "source.mp4", 4)
    handler = functools.partial(_Quiet, directory=str(tmp_path))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        params = {"quiet": True, "no_warnings": True, "outtmpl": {"default": str(tmp_path / "clip.%(ext)s")}}
        downloader._apply_ranges(params, [], "1", "3")
        url = f"http://127.0.0.1:{server.server_address[1]}/source.mp4"
        try:
            with yt_dlp.YoutubeDL(params) as ydl:
                ydl.process_ie_result({"id": "c", "title": "c", "ext": "mp4", "url": url, "duration": 4,
                                       "extractor": "test", "webpage_url": url}, download=True)
        finally:
            server.shutdown()
    # medium (the default) is subme=7; veryfast is subme=2
    written = (tmp_path / "clip.mp4").read_bytes()
    assert b"subme=2" in written and b"crf=21.0" in written
