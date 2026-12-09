"""yt-dlp's console text that nobody sees is not built (#145).

yt-dlp rendered its --print fields (a file name and three tables) at every
stage of every item, and formatted its progress bar and window title at every
progress callback, with nothing printed. downloader._install_quiet_console
skips that, and only that: a run that asks to print still prints.
"""
from unittest.mock import patch

import yt_dlp
from yt_dlp.downloader.http import HttpFD
from yt_dlp.postprocessor.common import PostProcessor

from mellow import downloader  # noqa: F401  (installs it)

INFO = {"id": "abc", "title": "Quiet", "ext": "mp4", "url": "https://example.com/v.mp4",
        "formats": [{"format_id": "1", "url": "https://example.com/v.mp4", "ext": "mp4"}]}


def test_installed_once():
    assert yt_dlp.YoutubeDL._forceprint._mellow
    before = yt_dlp.YoutubeDL._forceprint
    downloader._install_quiet_console()
    assert yt_dlp.YoutubeDL._forceprint is before


def test_a_stage_with_nothing_to_print_renders_nothing():
    ydl = yt_dlp.YoutubeDL({"quiet": True})
    with patch.object(ydl, "render_formats_table", side_effect=AssertionError("rendered")), \
            patch.object(ydl, "prepare_filename", side_effect=AssertionError("named")):
        for key in ("pre_process", "after_filter", "before_dl", "post_process", "after_move",
                    "after_video", "playlist"):
            assert ydl._forceprint(key, dict(INFO)) is None


def test_a_print_still_prints(capsys):
    ydl = yt_dlp.YoutubeDL({"quiet": True, "forceprint": {"post_process": ["%(title)s!"]}})
    ydl._forceprint("post_process", dict(INFO))
    assert capsys.readouterr().out.strip() == "Quiet!"
    # The --print fields of the "video" stage feed --get-title & co: yt-dlp's own
    assert ydl._forceprint("video", dict(INFO))["title"] == "Quiet"


def _progress(fd: HttpFD) -> dict:
    s = {"status": "downloading", "downloaded_bytes": 10, "total_bytes": 100, "speed": 5.0,
         "eta": 18, "elapsed": 2.0, "filename": "v.mp4", "info_dict": dict(INFO)}
    fd.report_progress(s)
    return s


def test_no_progress_bar_is_formatted_with_noprogress():
    ydl = yt_dlp.YoutubeDL({"quiet": True, "noprogress": True})
    fd = HttpFD(ydl, ydl.params)
    with patch.object(ydl, "evaluate_outtmpl", side_effect=AssertionError("formatted")):
        s = _progress(fd)
    assert s["speed"] == 5.0 and "_default_template" not in s


def test_the_bar_and_window_title_are_formatted_where_they_show():
    for params in ({"quiet": True}, {"quiet": True, "noprogress": True, "consoletitle": True}):
        ydl = yt_dlp.YoutubeDL(params)
        fd = HttpFD(ydl, ydl.params)
        with patch.object(ydl, "to_console_title"):
            assert "_default_template" in _progress(fd), params


def test_postprocessor_progress_is_formatted_only_where_it_shows():
    ydl = yt_dlp.YoutubeDL({"quiet": True})
    pp = PostProcessor(ydl)
    s = {"status": "started", "postprocessor": "Merger", "info_dict": dict(INFO)}
    with patch.object(ydl, "evaluate_outtmpl", side_effect=AssertionError("formatted")):
        pp.report_progress(s)
    assert s["_default_template"] == "Merger started"

    shown = yt_dlp.YoutubeDL({"progress_template": {"postprocess": "[pp] %(progress.status)s"}})
    with patch.object(shown, "to_screen") as screen:
        PostProcessor(shown).report_progress(dict(s))
    screen.assert_called_once_with("[pp] started", quiet=False)


def test_downloads_ask_for_no_progress_bar(tmp_path):
    seen = {}
    with patch.object(downloader, "_run_ydl",
                      side_effect=lambda url, opts, **kw: seen.update(opts) or None):
        downloader.download_video("https://example.com/v.mp4", str(tmp_path),
                                  {"mode": "video", "quality": "best", "container": "mp4"}, lambda e: None)
    assert seen.get("noprogress") is True
