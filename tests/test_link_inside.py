"""A file the history doesn't have is recognised by the link in its own tags (downloader._link_inside)."""
from unittest.mock import MagicMock, patch

import pytest

from mellow import downloader
from mellow.output_names import OutputNames

POST = "https://example.com/post/7"


@pytest.fixture
def named(tmp_path):
    """One download run: each item's name, given its id. All share the page's link and a title."""
    ydl = MagicMock()
    ydl.prepare_filename.side_effect = lambda info: str(tmp_path / f"Trip{info.get(downloader.DUP_FIELD) or ''}.mp4")

    def run(*ids, link=POST):
        names = OutputNames(lambda: False)
        pp = downloader._UniqueNamePP(ydl, names)
        out = []
        for vid in ids:
            info = {"id": vid, "extractor_key": "Pics", "webpage_url": link}
            pp.run(info)
            path = tmp_path / f"Trip{info[downloader.DUP_FIELD]}.mp4"
            out.append((path.name, path.exists()))
            path.write_bytes(b"x")
        names.release()
        return out
    with patch("mellow.downloader._link_inside", return_value=POST):
        yield run


def test_two_videos_of_one_post_with_one_title_are_both_saved_once(named):
    assert named("a", "b") == [("Trip.mp4", False), ("Trip [b].mp4", False)]
    assert named("a", "b") == [("Trip.mp4", True), ("Trip [b].mp4", True)]


def test_a_file_of_another_link_is_another_video(named):
    named("a")
    assert named("z", link="https://example.com/post/8") == [("Trip [z].mp4", False)]


@pytest.mark.parametrize("tags, link", [
    ({"format": {"tags": {"PURL": POST, "COMMENT": "nice"}}}, POST),
    ({"format": {"tags": {"comment": POST}}}, POST),
    ({"format": {}, "streams": [{"tags": {"purl": POST}}]}, POST),
    ({"format": {"tags": {"comment": "my favourite"}}}, None),
    ({}, None),
])
def test_the_link_is_read_from_any_tag_yt_dlp_puts_it_in(tmp_path, tags, link):
    with patch("yt_dlp.postprocessor.FFmpegPostProcessor") as probe:
        probe.return_value.get_metadata_object.return_value = tags
        assert downloader._link_inside(MagicMock(), tmp_path / "Trip.mkv") == link


def test_no_ffprobe_means_no_answer(tmp_path):
    with patch("yt_dlp.postprocessor.FFmpegPostProcessor", side_effect=OSError("no ffprobe")):
        assert downloader._link_inside(MagicMock(), tmp_path / "Trip.mkv") is None
