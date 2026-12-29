"""Files whose type MellowDLP never makes itself (.weba, .m4r, .ogg, .m4b…): their download, their
folder's sync and RE-TAG say the same as for any other file."""
import functools
import http.server
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from mellow import config, constants, downloader, ffmpeg_watch, music_tags, vault

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
SOUND = ["-f", "lavfi", "-i", "sine=duration=2"]
PICTURE = ["-f", "lavfi", "-i", "testsrc2=size=64x64:rate=10:duration=2"]
MADE_WITH = {"weba": [*SOUND, "-c:a", "libopus", "-f", "webm"], "m4r": [*SOUND, "-c:a", "aac", "-f", "mp4"],
             "f4a": [*SOUND, "-c:a", "aac", "-f", "mp4"], "f4b": [*SOUND, "-c:a", "aac", "-f", "mp4"],
             "ogx": [*SOUND, "-c:a", "libopus", "-f", "ogg"], "vorbis": [*SOUND, "-c:a", "libopus", "-f", "ogg"],
             "mk3d": [*PICTURE, "-c:v", "mpeg4", "-f", "matroska"], "divx": [*PICTURE, "-c:v", "mpeg4", "-f", "avi"]}


def _make(path: Path, *args: str) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(path)], check=True)
    return path


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def guess_type(self, path):
        return "application/octet-stream"


@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield folder, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@needs_ffmpeg
@pytest.mark.parametrize("ext", MADE_WITH)
def test_a_saved_file_is_not_a_failed_download(site, tmp_path, ext):
    folder, url = site
    _make(folder / f"song.{ext}", *MADE_WITH[ext])
    out, events = tmp_path / "out", []
    result = downloader.download_video(f"{url}/song.{ext}", str(out), {
        "mode": "video", "quality": "best", "container": "mp4", "embed_metadata": True}, events.append)
    assert [p.name for p in out.iterdir()] == [f"song.{ext}"]
    assert result == "success", [e for e in events if e.get("status") == "error"]
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", str(out / f"song.{ext}")],
                           capture_output=True, text=True, check=True).stdout
    assert re.search(r"title=song", probe, re.I), probe   # and it has its tags


@needs_ffmpeg
@pytest.mark.parametrize("ext, made_with", [
    ("weba", MADE_WITH["weba"]), ("m4b", [*SOUND, "-c:a", "aac", "-movflags", "+faststart", "-f", "mp4"]),
    ("m2ts", [*PICTURE, "-c:v", "mpeg2video", "-g", "5", "-f", "mpegts"])], ids=["weba", "m4b", "m2ts"])
def test_a_clip_of_one_is_cut(site, tmp_path, ext, made_with):
    folder, url = site
    _make(folder / f"song.{ext}", *made_with)
    out, events = tmp_path / "out", []
    result = downloader.download_video(f"{url}/song.{ext}", str(out), {
        "mode": "video", "quality": "best", "container": "mp4", "embed_metadata": True,
        "start_time": "0.5", "end_time": "1.5"}, events.append)
    assert result == "success", [e for e in events if e.get("status") == "error"]
    [clip] = out.iterdir()
    secs = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
                          capture_output=True, text=True, check=True).stdout
    assert 0.8 <= float(secs) <= 1.8


def test_only_an_output_ffmpeg_cannot_name_gets_a_format():
    line = ["ffmpeg", "-y", "-i", "file:a.weba", "-c", "copy", "file:a.temp.weba"]
    assert ffmpeg_watch.with_output_format(line) == [*line[:-1], "-f", "webm", line[-1]]
    for other in (["ffmpeg", "-i", "a.weba", "a.mp3"], ["ffmpeg", "-i", "a.weba", "-f", "null", "-"],
                  ["ffprobe", "-i", "a.weba"], ["ffmpeg", "-i", "x", "-f", "webm", "a.weba"]):
        assert ffmpeg_watch.with_output_format(other) == other


@pytest.mark.parametrize("names, fmt", [
    (["a.ogg", "b.ogg"], "opus"), (["a.m4b"], "m4a"), (["a.aiff", "b.aif"], "flac"), (["a.weba"], "opus"),
    (["a.wma"], "wav"),                                  # nothing near it: Config's default
    (["a.ogg", "b.oga", "c.opus", "d.mp3", "e.mp3"], "opus"),   # one family counts together
    (["a.mp3"], "mp3")])
def test_a_folder_syncs_as_what_it_holds_or_as_config_says(tmp_path, names, fmt):
    for n in names:
        (tmp_path / n).write_bytes(b"x")
    config.update_config(lambda c: c.update(default_audio_format="wav"))
    used = vault.build_sync_opts({}, None, config.load_config(), str(tmp_path))
    assert used["sync_audio"] is True and used["audio_format"] == fmt


def test_the_nearest_formats_are_ones_a_download_makes():
    assert set(constants.AUDIO_FORMAT_LIKE.values()) <= set(constants.AUDIO_FORMATS)
    assert {f".{e}" for e in constants.AUDIO_FORMAT_LIKE} <= constants.AUDIO_EXTS


@needs_ffmpeg
@pytest.mark.needs_module("mutagen")
@pytest.mark.parametrize("ext, codec", [("m4b", "aac"), ("oga", "libopus"), ("m4r", "aac"), ("wma", "wmav2"), ("aiff", "pcm_s16be")])
def test_retag_writes_what_a_player_reads(tmp_path, ext, codec):
    fmt = ["-f", "mp4"] if ext == "m4r" else ["-write_id3v2", "1"] if ext == "aiff" else []
    f = _make(tmp_path / f"song.{ext}", *SOUND, "-c:a", codec, "-metadata", "artist=RickAstleyVEVO", *fmt)
    assert music_tags.retag_folder(tmp_path, "Chill Mix", {f.name: 3})["tagged"] == 1
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", str(f)],
                          capture_output=True, text=True, check=True).stdout.lower()
    for tag in ("album=chill mix", "artist=rick astley", "album_artist=various artists", "track=3"):
        assert tag in tags, tags
    assert music_tags.retag_folder(tmp_path, "Chill Mix", {f.name: 3})["unchanged"] == 1


def test_the_page_counts_the_files_retag_writes():
    js = (Path(__file__).resolve().parent.parent / "gui" / "lib" / "constants.js").read_text(encoding="utf-8")
    listed = re.search(r"TAGGABLE_AUDIO = \[(.*?)\]", js, re.S).group(1)
    assert {f".{e}" for e in re.findall(r"'(\w+)'", listed)} == (music_tags.TAGGABLE_EXTS & constants.MEDIA_EXTS)
