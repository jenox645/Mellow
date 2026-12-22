"""#233 C: a title that starts with dots ("...Baby One More Time") was saved as a hidden file, which the
Vault leaves out. Default names lose those dots, as a typed FILE NAME already did."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yt_dlp

from mellow import analytics, downloader

VIDEO = {"id": "aaaaaaaaaaa", "title": "...Baby One More Time", "ext": "mp4", "uploader": ".anon", "extractor": "youtube",
         "webpage_url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}


@pytest.mark.parametrize("name, template, visible", [
    ("...Baby.mp4", "%(title)s.%(ext)s", "Baby.mp4"),
    ("... Baby.f1.mp4", "%(title)s.%(ext)s", "Baby.f1.mp4"),
    ("....mp4", "%(title)s.%(ext)s", "_.mp4"),                              # nothing but dots
    ("...Baby", "%(title)s", "Baby"),                                       # no extension in the template
    ("/home/me/.music/.anon/...Baby.mp4", "/home/me/.music/%(uploader)s/%(title)s.%(ext)s", "/home/me/.music/anon/Baby.mp4"),
    (".hidden/...Baby.mp4", ".hidden/%(title)s.%(ext)s", ".hidden/Baby.mp4"),
    ("....Baby.mp4", ".%(title)s.%(ext)s", "....Baby.mp4"),                 # the template asks for a dot
    ("Song...mp4", "%(title)s.%(ext)s", "Song...mp4"),
    ("1 - ...Baby.mp4", "%(playlist_index)s - %(title)s.%(ext)s", "1 - ...Baby.mp4"),
])
def test_the_dots_a_title_starts_with(name, template, visible):
    assert downloader._visible_name(name, template) == visible


def _named(out_dir: Path, info=VIDEO, template="%(uploader)s/%(title)s.%(ext)s", **kinds) -> str:
    with yt_dlp.YoutubeDL({"outtmpl": str(out_dir / template), "windows_filenames": True, "quiet": True}) as ydl:
        downloader._name_visibly(ydl)
        return Path(ydl.prepare_filename(dict(info), **kinds)).relative_to(out_dir).as_posix()


def test_every_file_of_a_download_gets_the_visible_name(tmp_path):
    assert _named(tmp_path / ".mine") == "anon/Baby One More Time.mp4"
    assert _named(tmp_path, dir_type="thumbnail") == "anon/Baby One More Time.mp4"
    assert _named(tmp_path, dir_type="temp") == "anon/Baby One More Time.mp4"


def test_a_file_already_saved_with_its_dots_keeps_its_name(tmp_path):
    old = tmp_path / "...Baby One More Time.mp3"
    old.write_bytes(b"x")
    template = "%(title)s.%(ext)s"
    assert _named(tmp_path, template=template) == "Baby One More Time.mp4"            # somebody else's, for all we know
    analytics.record_download({"url": VIDEO["webpage_url"], "title": VIDEO["title"], "status": "success", "file_path": str(old)})
    assert _named(tmp_path, template=template) == "...Baby One More Time.mp4"
    other = {**VIDEO, "id": "bbbbbbbbbbb", "webpage_url": "https://www.youtube.com/watch?v=bbbbbbbbbbb"}
    assert _named(tmp_path, other, template) == "Baby One More Time.mp4"


def test_the_feeds_file_name_shows_it_without_dots():
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        assert downloader.default_file_name(ydl, VIDEO) == "Baby One More Time"
        assert downloader.default_file_name(ydl, VIDEO, "%(uploader)s/%(title)s.%(ext)s") == "Baby One More Time"
        assert downloader.default_file_name(ydl, VIDEO, ".%(id)s.%(ext)s") == ".aaaaaaaaaaa"


def test_a_file_name_the_history_cant_be_asked_about_is_still_visible(tmp_path):
    with patch("mellow.analytics.sources_of", return_value=[]):
        assert _named(tmp_path, template="%(title)s.%(ext)s") == "Baby One More Time.mp4"
