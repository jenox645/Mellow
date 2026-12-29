"""The canary must fail on extractor breakage but not on a blocked runner."""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import yt_dlp

_spec = importlib.util.spec_from_file_location(
    'canary', Path(__file__).resolve().parent.parent / 'scripts' / 'canary.py')
canary = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = canary      # its dataclass looks its own module up
_spec.loader.exec_module(canary)

ZOO, RICK, ARCHIVE = canary.VIDEO_URLS
BOT = "ERROR: [youtube] x: Sign in to confirm you're not a bot. Use --cookies-from-browser ..."
NO_FORMAT = ('ERROR: [youtube] x: Requested format is not available. '
             'Use --list-formats for a list of available formats')


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """The waits before a second try, none of them for real."""
    done = []
    monkeypatch.setattr(canary, 'sleep', done.append)
    return done


def _answers(by_url):
    """A get_video_info giving these videos their error; a list is one answer per try, None a success."""
    def video(url):
        err = by_url.get(url)
        if isinstance(err, list):
            err = err.pop(0)
        if err:
            raise RuntimeError(err)
        return {'title': 'T'}
    return video


def _run(video_side_effect, playlist_side_effect=None):
    with patch('mellow.downloader.get_video_info', side_effect=video_side_effect), \
            patch('mellow.downloader.get_playlist_items',
                  side_effect=playlist_side_effect or (lambda url: [{'id': 'x'}])):
        return canary.main()


def test_all_probes_ok():
    assert _run(lambda url: {'title': 'T'}) == 0


def test_login_wall_is_a_warning_not_a_failure(capsys):
    def video(url):
        if 'archive.org' in url:
            raise RuntimeError('ERROR: [vimeo] 1: The web client only works when logged-in. '
                               'Use --cookies, --cookies-from-browser ...')
        return {'title': 'T'}
    assert _run(video) == 0
    assert '::warning title=Canary probe blocked::' in capsys.readouterr().out


def test_bot_check_on_every_probe_is_inconclusive_not_red(capsys):
    def blocked(url):
        raise RuntimeError("ERROR: [youtube] x: Sign in to confirm you're not a bot.")
    assert _run(blocked, blocked) == 0
    assert 'Canary inconclusive' in capsys.readouterr().out


def test_extractor_breakage_fails_the_run(capsys):
    def video(url):
        raise RuntimeError('ERROR: [youtube] x: Unable to extract player response')
    assert _run(video) == 1
    assert '::error title=Canary probe failed::' in capsys.readouterr().out


def test_empty_result_counts_as_breakage():
    assert _run(lambda url: {}) == 1
    assert _run(lambda url: {'title': 'T'}, lambda url: []) == 1


@pytest.mark.parametrize('bot, formatless', [(ZOO, RICK), (RICK, ZOO)])
def test_no_format_next_to_a_bot_check_is_blocked(capsys, waits, bot, formatless):
    """2026-12-28, whichever of the two videos comes first."""
    assert _run(_answers({bot: BOT, formatless: NO_FORMAT})) == 0
    out = capsys.readouterr().out
    assert out.count('::warning title=Canary probe blocked::') == 2
    assert '::error' not in out
    assert '2/4 probes passed, 2 blocked.' in out
    assert waits == []              # nothing looked broken


def test_a_bot_check_on_the_playlist_counts_too():
    def playlist(url):
        raise RuntimeError(BOT)
    assert _run(_answers({RICK: NO_FORMAT}), playlist) == 0


def test_no_format_without_a_bot_check_still_fails_the_run(capsys, waits):
    """What a real break looks like."""
    assert _run(_answers({RICK: NO_FORMAT})) == 1
    out = capsys.readouterr().out
    assert f'::error title=Canary probe failed::{RICK}' in out
    assert waits == [canary.RETRY_WAIT_SECS]


def test_no_format_on_every_video_still_fails_the_run():
    assert _run(_answers({ZOO: NO_FORMAT, RICK: NO_FORMAT})) == 1


def test_another_error_next_to_a_bot_check_still_fails_the_run(capsys):
    assert _run(_answers({ZOO: BOT, RICK: 'ERROR: [youtube] x: Unable to extract player response'})) == 1
    out = capsys.readouterr().out
    assert f'::warning title=Canary probe blocked::{ZOO}' in out
    assert f'::error title=Canary probe failed::{RICK}' in out


def test_only_youtubes_own_bot_check_and_videos_count():
    """archive.org without a format isn't YouTube refusing; nor is archive.org's refusal YouTube's."""
    assert _run(_answers({ZOO: BOT, ARCHIVE: NO_FORMAT})) == 1
    assert _run(_answers({ARCHIVE: BOT, RICK: NO_FORMAT})) == 1


def test_a_login_wall_that_is_no_bot_check_proves_nothing_about_the_others():
    assert _run(_answers({ZOO: 'ERROR: [youtube] x: Sign in to confirm your age', RICK: NO_FORMAT})) == 1


def test_a_broken_probe_that_passes_the_second_time_is_fine(capsys, waits):
    tries = [NO_FORMAT, None]
    assert _run(_answers({RICK: tries})) == 0
    assert tries == []
    assert waits == [canary.RETRY_WAIT_SECS]
    assert '4/4 probes passed, 0 blocked.' in capsys.readouterr().out


def test_only_the_broken_probes_are_tried_again_and_once():
    seen = []

    def video(url):
        seen.append(url)
        if url == ARCHIVE:
            raise RuntimeError('ERROR: [archive.org] x: timed out')
        return {'title': 'T'}
    assert _run(video) == 1
    assert seen == [ZOO, RICK, ARCHIVE, ARCHIVE]


def test_a_second_try_that_meets_the_bot_check_is_blocked_and_so_is_its_neighbour():
    assert _run(_answers({ZOO: [NO_FORMAT, BOT], RICK: NO_FORMAT})) == 0


def test_what_ytdlp_warned_about_is_printed_for_a_failing_probe_only(capsys):
    """Through a real YoutubeDL as quiet as the app's."""
    def video(url):
        with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True}) as ydl:
            if url == ZOO:
                ydl.report_warning('a passing probe is quiet')
            if url == RICK:
                ydl.report_warning('[youtube] x: n challenge solving failed:\n  no solver', only_once=True)
                ydl.report_warning('[youtube] x: n challenge solving failed:\n  no solver', only_once=True)
                raise RuntimeError(NO_FORMAT)
        return {'title': 'T'}
    before = yt_dlp.YoutubeDL.report_warning
    assert _run(video) == 1
    out = capsys.readouterr().out
    assert out.count('yt-dlp warned: [youtube] x: n challenge solving failed: no solver') == 2   # one per try
    assert 'a passing probe is quiet' not in out
    assert yt_dlp.YoutubeDL.report_warning is before


def test_every_youtube_probe_blocked_is_said_even_when_archive_org_passed(capsys):
    def playlist(url):
        raise RuntimeError(BOT)
    assert _run(_answers({ZOO: BOT, RICK: NO_FORMAT}), playlist) == 0
    out = capsys.readouterr().out
    assert '::warning title=Canary inconclusive::Every YouTube probe was blocked' in out
    assert '1/4 probes passed, 3 blocked.' in out


def test_one_youtube_probe_that_passed_is_an_answer(capsys):
    assert _run(_answers({ZOO: BOT, RICK: BOT})) == 0
    assert 'Canary inconclusive' not in capsys.readouterr().out
