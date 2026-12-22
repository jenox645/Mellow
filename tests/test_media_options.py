
"""The yt-dlp options built for cover art, trimming, the webm container and
SponsorBlock.

Each of these was silently broken at some point: cover art was never embedded
(yt-dlp only embeds a thumbnail it wrote itself), trims crashed on the range
format, webm asked for an m4a audio stream it cannot hold, and SponsorBlock
looked the segments up without ever cutting them out.
"""
import os
import re
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mellow import downloader, ffmpeg_locate, vault
from mellow.constants import SPONSORBLOCK_REMOVE_CATEGORIES

FFMPEG = '/usr/bin/ffmpeg'


def _opts_for(tmp_dir, opts, ffmpeg=FFMPEG, info=None):
    """Run download_video against a fake YoutubeDL; return (ydl_opts, ydl, events)."""
    ydl = MagicMock()
    ydl.extract_info.return_value = info or {'title': 'T', 'id': 'abc'}
    ydl._download_retcode = 0
    cls = MagicMock()
    cls.return_value.__enter__.return_value = ydl
    events = []
    with patch('mellow.downloader.yt_dlp.YoutubeDL', cls), \
            patch('mellow.downloader.find_ffmpeg', return_value=ffmpeg):
        assert downloader.download_video('https://youtu.be/abc', tmp_dir, opts, events.append) \
            == 'success', events
    return cls.call_args[0][0], ydl, events


# ── cover art ──────────────────────────────────────────────────────────────────

def test_embed_thumbnail_makes_ytdlp_write_and_keep_the_thumbnail(tmp_dir):
    ydl_opts, ydl, _ = _opts_for(tmp_dir, {'mode': 'audio', 'embed_thumbnail': True})
    assert ydl_opts['writethumbnail'] is True
    # No stray "<playlist name>.jpg" next to the items
    assert ydl_opts['outtmpl']['pl_thumbnail'] == ''
    # The default name: the title (cut to fit a file name), " [id]" when another
    # video's file has that name, and the extension
    assert re.search(r'%\(title\)\.\d+[Bs]%\(mellow_dup\|\)s\.%\(ext\)s$', ydl_opts['outtmpl']['default'])
    assert {'key': 'FFmpegThumbnailsConvertor', 'format': 'jpg', 'when': 'before_dl'} \
        in ydl_opts['postprocessors']
    (pp,), kwargs = ydl.add_post_processor.call_args
    assert isinstance(pp, downloader._EmbedThumbnailBestEffort)
    assert pp._already_have_thumbnail is True, "the .jpg doubles as the vault sidecar"
    assert kwargs == {'when': 'post_process'}


def test_no_thumbnail_work_when_embedding_is_off_or_ffmpeg_is_missing(tmp_dir):
    for opts, ffmpeg in (({'embed_thumbnail': False}, FFMPEG), ({'embed_thumbnail': True}, None)):
        ydl_opts, ydl, _ = _opts_for(tmp_dir, opts, ffmpeg=ffmpeg)
        assert 'writethumbnail' not in ydl_opts
        assert isinstance(ydl_opts['outtmpl'], str)
        added = [type(c.args[0]).__name__ for c in ydl.add_post_processor.call_args_list]
        assert not [name for name in added if 'Thumbnail' in name], added


def test_failed_embed_does_not_fail_the_download(tmp_path):
    media = tmp_path / 'Song.wav'
    media.write_bytes(b'x')
    leftover = tmp_path / 'Song.temp.wav'
    leftover.write_bytes(b'')
    pp = downloader._EmbedThumbnailBestEffort(None, already_have_thumbnail=True)
    info = {'filepath': str(media)}
    error = downloader.yt_dlp.utils.PostProcessingError('Supported filetypes ...')
    with patch.object(downloader.yt_dlp.postprocessor.EmbedThumbnailPP, 'run', side_effect=error), \
            patch.object(pp, 'report_warning') as warn:
        assert pp.run(info) == ([], info)
    warn.assert_called_once()
    assert media.exists() and not leftover.exists()


# ── trimming ───────────────────────────────────────────────────────────────────

def _ranges(ydl_opts, duration=100):
    return list(ydl_opts['download_ranges']({'duration': duration}, None))


def test_trim_range_is_usable_by_ytdlp(tmp_dir):
    with patch('mellow.ffmpeg_locate.encoders', return_value=frozenset({'libx264'})):
        ydl_opts, _, _ = _opts_for(tmp_dir, {'start_time': '0:05', 'end_time': '1:10'})
    assert _ranges(ydl_opts) == [{'start_time': 5.0, 'end_time': 70.0}]
    assert ydl_opts['force_keyframes_at_cuts'] is True


X264_BUILD = frozenset({'libx264', 'aac', 'libvpx-vp9', 'mpeg4'})
FFMPEG_FREE = frozenset({'aac', 'libvpx-vp9', 'mpeg4', 'libopenh264'})   # Fedora's: no libx264


@pytest.mark.parametrize('opts, found, exact, warned', [
    ({'container': 'mp4'}, X264_BUILD, True, False),
    ({'container': 'mkv'}, X264_BUILD, True, False),
    ({'container': 'mp4'}, None, True, False),              # couldn't ask: as before
    # Re-encoding there gave MPEG-4 Part 2 at 200 kb/s, or took an hour (libvpx-vp9)
    ({'container': 'mp4'}, FFMPEG_FREE, False, True),
    ({'container': 'webm'}, X264_BUILD, False, True),
    # Audio frames are milliseconds: exact without re-encoding (the conversion encodes once)
    ({'mode': 'audio', 'audio_format': 'mp3'}, X264_BUILD, False, False),
    ({'mode': 'audio', 'audio_format': 'opus'}, FFMPEG_FREE, False, False),
])
def test_a_clip_is_re_encoded_at_its_cuts_only_with_libx264(tmp_dir, opts, found, exact, warned):
    with patch('mellow.ffmpeg_locate.encoders', return_value=found):
        ydl_opts, _, events = _opts_for(tmp_dir, {**opts, 'start_time': '0:05', 'end_time': '1:10'})
    assert ydl_opts.get('force_keyframes_at_cuts', False) is exact
    # A faster x264 preset, only where the cut re-encodes
    faster = {'ffmpeg_o': ['-preset', 'veryfast', '-crf', '21']}
    assert ydl_opts.get('external_downloader_args') == (faster if exact else None)
    assert _ranges(ydl_opts) == [{'start_time': 5.0, 'end_time': 70.0}]
    notes = [e for e in events if e.get('code') == 'clip_keyframes']
    assert len(notes) == (1 if warned else 0)
    if warned:
        assert 'keyframes' in notes[0]['message']


def test_no_clip_no_keyframe_question(tmp_dir):
    with patch('mellow.ffmpeg_locate.encoders') as asked:
        ydl_opts, _, events = _opts_for(tmp_dir, {'container': 'webm'})
    asked.assert_not_called()
    assert 'download_ranges' not in ydl_opts and not [e for e in events if e.get('code') == 'clip_keyframes']


def test_the_encoders_an_ffmpeg_build_has(tmp_path):
    exe = tmp_path / 'ffmpeg'
    exe.write_bytes(b'')
    listing = ("Encoders:\n V..... = Video\n A..... = Audio\n ------\n"
               " V....D libx264              libx264 H.264 / AVC\n"
               " V....D libvpx-vp9           libvpx VP9 (codec vp9)\n"
               " A....D aac                  AAC (Advanced Audio Coding)\n")
    with patch('mellow.ffmpeg_locate.subprocess.run') as run:
        run.return_value.stdout = listing
        assert ffmpeg_locate.encoders(str(exe)) == {'libx264', 'libvpx-vp9', 'aac'}
        assert ffmpeg_locate.encoders(str(exe)) == {'libx264', 'libvpx-vp9', 'aac'}
        assert run.call_count == 1                                  # asked once per build
    with patch('mellow.ffmpeg_locate.subprocess.run', side_effect=OSError):
        os.utime(exe, (1, 1))                                        # another build (GET FFMPEG)
        assert ffmpeg_locate.encoders(str(exe)) is None
    assert ffmpeg_locate.encoders(str(tmp_path / 'gone')) is None


def test_trim_with_only_one_end_given(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'start_time': '12'})
    assert _ranges(ydl_opts) == [{'start_time': 12.0, 'end_time': float('inf')}]
    ydl_opts, _, _ = _opts_for(tmp_dir, {'end_time': '30'})
    assert _ranges(ydl_opts) == [{'start_time': 0, 'end_time': 30.0}]


# ── SponsorBlock ───────────────────────────────────────────────────────────────

CATEGORIES = list(SPONSORBLOCK_REMOVE_CATEGORIES)


def _keys(ydl_opts):
    return [pp['key'] for pp in ydl_opts['postprocessors']]


def test_sponsorblock_cuts_the_segments_out(tmp_dir):
    ydl_opts, _, events = _opts_for(tmp_dir, {
        'sponsorblock': True, 'embed_chapters': True, 'embed_metadata': True})
    pps = ydl_opts['postprocessors']
    # The lookup has to happen before the download, like the CLI does it
    assert {'key': 'SponsorBlock', 'categories': CATEGORIES, 'when': 'after_filter'} in pps
    # ...and something has to act on what it found
    assert {'key': 'ModifyChapters', 'remove_sponsor_segments': CATEGORIES} in pps
    keys = _keys(ydl_opts)
    assert keys.index('ModifyChapters') < keys.index('FFmpegMetadata'), \
        "chapters are written after the cut, or they point at the uncut video"
    assert 'warning' not in [e['status'] for e in events]


def test_sponsorblock_is_off_unless_asked_for(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'embed_chapters': True, 'embed_metadata': True})
    assert _keys(ydl_opts) == ['FFmpegMetadata']


def test_sponsorblock_cuts_the_converted_audio_file(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio', 'audio_format': 'mp3',
                                         'sponsorblock': True, 'embed_metadata': True})
    post_process = [pp['key'] for pp in ydl_opts['postprocessors'] if 'when' not in pp]
    assert post_process == ['FFmpegExtractAudio', 'ModifyChapters', 'FFmpegMetadata']


def test_subtitles_are_embedded_before_the_cut(tmp_dir):
    """Embedded afterwards they would keep the uncut video's timing."""
    ydl_opts, _, _ = _opts_for(tmp_dir, {'sponsorblock': True, 'embed_subs': True})
    keys = _keys(ydl_opts)
    assert keys.index('FFmpegEmbedSubtitle') < keys.index('ModifyChapters')
    assert ydl_opts['writesubtitles'] is True


def test_subtitles_are_still_embedded_without_sponsorblock(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'embed_subs': True})
    assert {'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': False} \
        in ydl_opts['postprocessors']
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio', 'embed_subs': True})
    assert 'FFmpegEmbedSubtitle' not in _keys(ydl_opts)


def test_sponsorblock_needs_ffmpeg(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'sponsorblock': True}, ffmpeg=None)
    assert ydl_opts['postprocessors'] == []


def test_sponsorblock_is_skipped_for_a_trimmed_download(tmp_dir):
    """Segment times refer to the whole video, not to the trimmed file."""
    ydl_opts, _, events = _opts_for(tmp_dir, {'sponsorblock': True, 'start_time': '0:10',
                                              'end_time': '0:40', 'embed_metadata': True})
    assert _keys(ydl_opts) == ['FFmpegMetadata']
    warnings = [e for e in events if e['status'] == 'warning']
    assert [w['code'] for w in warnings] == ['sponsorblock_skipped']
    complete = next(e for e in events if e['status'] == 'complete')
    assert complete['warning'] == warnings[0]['message']


def test_library_sync_passes_the_entry_flag_through(tmp_dir):
    lib = {'quality': '720p', 'mode': 'VIDEO', 'embed_thumbnail': False,
           'embed_chapters': True, 'embed_metadata': True, 'sponsorblock': True}
    ydl_opts, _, _ = _opts_for(tmp_dir, vault.build_sync_opts({}, lib, {}))
    assert _keys(ydl_opts) == ['SponsorBlock', 'ModifyChapters', 'FFmpegMetadata']
    ydl_opts, _, _ = _opts_for(
        tmp_dir, vault.build_sync_opts({}, dict(lib, sponsorblock=False), {}))
    assert _keys(ydl_opts) == ['FFmpegMetadata']


def test_ytdlp_accepts_the_sponsorblock_postprocessors():
    """The real YoutubeDL must take these dicts and queue them in CLI order."""
    pps = downloader._build_postprocessors(
        {'embed_chapters': True, 'embed_metadata': True}, embed_subs=True, cut_sponsors=True)
    with downloader.yt_dlp.YoutubeDL({'postprocessors': pps, 'quiet': True}) as ydl:
        assert [pp.PP_NAME for pp in ydl._pps['after_filter']] == ['SponsorBlock']
        queued = ydl._pps['post_process']
        assert [pp.PP_NAME for pp in queued] == ['EmbedSubtitle', 'ModifyChapters', 'Metadata']
        assert queued[1]._remove_sponsor_segments == set(CATEGORIES)


def test_history_records_the_length_of_the_cut_file(tmp_dir):
    from mellow import analytics
    saved = Path(tmp_dir) / 'T.mp4'
    saved.write_bytes(b'x')
    # ModifyChapters shortens the download's duration, not the video's
    info = {'title': 'T', 'id': 'abc', 'duration': 236,
            'requested_downloads': [{'filepath': str(saved), 'duration': 220.9}]}
    _opts_for(tmp_dir, {'sponsorblock': True}, info=info)
    assert analytics.get_history()[0]['duration_seconds'] == 221


# ── containers ─────────────────────────────────────────────────────────────────

def test_webm_asks_for_streams_webm_can_hold(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'quality': '720p', 'container': 'webm'})
    first_choice = ydl_opts['format'].split('/')[0]
    assert first_choice == 'bestvideo[height<=720][ext=webm]+bestaudio[ext=webm]'
    assert 'm4a' not in ydl_opts['format']
    # An impossible merge must land in mkv instead of failing in ffmpeg
    assert ydl_opts['merge_output_format'] == 'webm/mkv'


def test_other_containers_keep_the_quality_map(tmp_dir):
    for container in ('mp4', 'mkv'):
        ydl_opts, _, _ = _opts_for(tmp_dir, {'quality': '4k', 'container': container})
        assert ydl_opts['format'] == downloader.QUALITY_MAP['4k']
        assert ydl_opts['merge_output_format'] == container


def test_custom_format_wins_over_container_defaults(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'container': 'webm', 'custom_format': 'bv*+ba'})
    assert ydl_opts['format'] == 'bv*+ba'


# ── progress hook ──────────────────────────────────────────────────────────────

def test_merged_download_reports_item_done_once(tmp_path):
    """yt-dlp fires 'finished' per stream (video, then audio) of one item."""
    events = []
    now = time.monotonic()
    tracker = {'samples': [], 't0': now, 'item_t0': now, 'item_sample_start': 0, 'items': {}}
    hook = downloader._make_progress_hook(
        events.append, None, tracker, threading.Event(), threading.Event(), save_sidecar=False)
    for name in ('T.f137.mp4', 'T.f140.m4a', 'U.f137.mp4'):
        (tmp_path / name).write_bytes(b'x')
    for name in ('T.f137.mp4', 'T.f140.m4a'):
        hook({'status': 'finished', 'filename': str(tmp_path / name), 'info_dict': {'id': 'abc', 'title': 'T'}})
    hook({'status': 'finished', 'filename': str(tmp_path / 'U.f137.mp4'), 'info_dict': {'id': 'xyz', 'title': 'U'}})
    assert [e['video_id'] for e in events if e['status'] == 'item_done'] == ['abc', 'xyz']
    assert [e['status'] for e in events].count('processing') == 3


def test_the_hook_sends_a_few_progress_events_a_second(monkeypatch):
    """yt-dlp calls the hook for every block (350 a second on a fast DASH
    download): the page gets a file's first and last block and at most one
    event every PROGRESS_EVENT_MIN_SECS in between (#145). The speed average
    still sees every block."""
    clock = [100.0]
    monkeypatch.setattr(downloader.time, 'monotonic', lambda: clock[0])
    events = []
    tracker = {'samples': [], 't0': 0, 'item_t0': 0, 'item_sample_start': 0, 'items': {}}
    hook = downloader._make_progress_hook(
        events.append, None, tracker, threading.Event(), threading.Event(), save_sidecar=False)

    def block(name, done, total=1000, speed=50):
        hook({'status': 'downloading', 'filename': f'/x/{name}', 'downloaded_bytes': done,
              'total_bytes': total, 'speed': speed, 'info_dict': {'title': 'T'}})

    for done in range(10, 1000, 10):            # 99 blocks in no time: only the first goes out
        block('T.f137.mp4', done)
    assert [e['downloaded'] for e in events] == [10]
    clock[0] += downloader.PROGRESS_EVENT_MIN_SECS
    block('T.f137.mp4', 995)                    # the interval has passed
    block('T.f137.mp4', 1000)                   # the file's last block
    block('T.f140.m4a', 5, total=100)           # the next file's first block
    assert [(e['filename'], e['downloaded'], e['pct']) for e in events] == [
        ('T.f137.mp4', 10, 1.0), ('T.f137.mp4', 995, 99.5),
        ('T.f137.mp4', 1000, 100.0), ('T.f140.m4a', 5, 5.0)]
    assert events[0]['current_item_title'] == 'T' and events[0]['speed'] == 50
    assert len(tracker['samples']) == 102


def test_hook_leaves_the_thumbnail_to_ytdlp_when_embedding(tmp_path):
    done = tmp_path / 'T.mp4'
    done.write_bytes(b'x')
    now = time.monotonic()
    tracker = {'samples': [], 't0': now, 'item_t0': now, 'item_sample_start': 0, 'items': {}}
    finished = {'status': 'finished', 'filename': str(done),
                'info_dict': {'id': 'abc', 'thumbnail': 'http://x/t.jpg'}}
    with patch('mellow.downloader._save_thumbnail_sidecar') as save:
        downloader._make_progress_hook(lambda e: None, None, dict(tracker, items={}),
                                       threading.Event(), threading.Event(),
                                       save_sidecar=False)(finished)
        save.assert_not_called()
        downloader._make_progress_hook(lambda e: None, None, dict(tracker, items={}),
                                       threading.Event(), threading.Event())(finished)
        assert save.call_count == 1 and save.call_args.args[:2] == (str(done), 'http://x/t.jpg')


# ── ffmpeg found outside PATH ──────────────────────────────────────────────────

def test_ffmpeg_found_off_path_is_added_to_path(tmp_path):
    """yt-dlp's ffmpeg downloader (trims) only looks on PATH."""
    fake = tmp_path / ffmpeg_locate._EXE
    fake.write_bytes(b'')
    with patch('mellow.ffmpeg_locate._search', return_value=str(fake)):
        assert ffmpeg_locate.find_ffmpeg(refresh=True) == str(fake)
    parts = os.environ['PATH'].split(os.pathsep)
    assert parts[0] == str(tmp_path)
    with patch('mellow.ffmpeg_locate._search', return_value=str(fake)):
        ffmpeg_locate.find_ffmpeg(refresh=True)
    assert os.environ['PATH'].split(os.pathsep).count(str(tmp_path)) == 1


def test_playlists_skip_shorts_and_live_streams_as_configured(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'library', 'skip_shorts': True, 'skip_live': True})
    skip = ydl_opts['match_filter']
    assert skip({'id': 's', 'media_type': 'short'}, incomplete=False)
    assert skip({'id': 'l', 'live_status': 'is_live'}, incomplete=False)
    assert skip({'id': 'u', 'live_status': 'is_upcoming'}, incomplete=False)
    assert skip({'id': 'v', 'media_type': 'video', 'live_status': 'not_live'}, incomplete=False) is None
    assert skip({'id': 'r', 'media_type': 'livestream', 'live_status': 'was_live'}, incomplete=False) is None
    # a flat playlist entry carries neither field yet
    assert skip({'id': 'f'}, incomplete=True) is None


def test_a_single_link_is_never_filtered(tmp_dir):
    """What the user pasted is what they asked for, Short or not."""
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'video', 'skip_shorts': True, 'skip_live': True})
    assert 'match_filter' not in ydl_opts


def test_skip_settings_reach_every_download(client, tmp_dir):
    from unittest.mock import patch

    from mellow import jobs
    from mellow.config import download_settings, load_config
    assert download_settings(load_config())['skip_live'] is True
    assert download_settings(load_config())['skip_shorts'] is False
    client.post('/api/config', json={'skip_shorts': True})
    with patch('mellow.downloader.download_video') as dl:
        client.post('/api/download', json={'url': 'https://youtube.com/playlist?list=X', 'output_dir': tmp_dir})
        assert jobs.manager.wait_idle(10)
    assert dl.call_args[0][2]['skip_shorts'] is True


CHAPTERS = [{'index': 2, 'title': 'Verse', 'start': 30, 'end': 90}, {'index': 5, 'title': 'Outro', 'start': 200, 'end': 240}]


def _outtmpl(ydl_opts):
    tmpl = ydl_opts['outtmpl']
    tmpl = tmpl['default'] if isinstance(tmpl, dict) else tmpl
    tmpl = tmpl.replace('\\', '/')  # the template is joined with the OS separator
    # Free-text fields come cut to fit a file name ("%(title).182B"): compare the fields
    return re.sub(r'\)\.\d+[Bs]', ')s', tmpl)


def test_chosen_chapters_become_one_named_file_each(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio', 'chapters': CHAPTERS, 'start_time': '0:05'})
    sections = list(ydl_opts['download_ranges']({}, None))
    assert sections == [{'start_time': 30.0, 'end_time': 90.0, 'title': 'Verse', 'index': 2},
                        {'start_time': 200.0, 'end_time': 240.0, 'title': 'Outro', 'index': 5}]
    assert 'force_keyframes_at_cuts' not in ydl_opts   # audio: an exact cut without re-encoding
    # a name per chapter, or each section would overwrite the last
    assert _outtmpl(ydl_opts).endswith('%(title)s - %(section_number)02d %(section_title)s.%(ext)s')


def test_chapters_keep_a_custom_template_and_skip_sponsorblock(tmp_dir):
    ydl_opts, _, events = _opts_for(tmp_dir, {'chapters': CHAPTERS, 'sponsorblock': True,
                                              'filename_template': '%(uploader)s/%(title)s.%(ext)s'})
    assert _outtmpl(ydl_opts).endswith(
        '%(uploader)s/%(title)s - %(section_number)02d %(section_title)s.%(ext)s')
    assert not any(pp['key'] in ('SponsorBlock', 'ModifyChapters') for pp in ydl_opts['postprocessors'])
    assert any(e.get('code') == 'sponsorblock_skipped' for e in events)


def test_bad_chapters_are_refused(tmp_dir):
    from unittest.mock import patch
    for bad in ([{'start': 'x', 'end': 5}], [{'start': 50, 'end': 10}], [{'title': 'no times'}]):
        events = []
        with patch('mellow.downloader.find_ffmpeg', return_value=FFMPEG), \
                patch('mellow.downloader.yt_dlp.YoutubeDL') as ydl:
            assert downloader.download_video('https://youtu.be/abc', tmp_dir, {'chapters': bad},
                                             events.append) == 'error'
        assert not ydl.called and 'hapter' in events[-1]['message']


def test_info_lists_the_videos_chapters():
    info = {'chapters': [{'start_time': 0, 'end_time': 61.5, 'title': 'Intro'},
                         {'start_time': 61.5, 'end_time': 300, 'title': ''}]}
    assert downloader._chapter_list(info) == [
        {'index': 1, 'title': 'Intro', 'start': 0.0, 'end': 61.5},
        {'index': 2, 'title': 'Chapter 2', 'start': 61.5, 'end': 300.0}]
    assert downloader._chapter_list({'chapters': None}) is None


def test_subtitles_use_the_configured_languages_and_embed_only_by_default(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'embed_subs': True, 'sub_langs': ' en , de ,', 'auto_subs': True})
    assert ydl_opts['writesubtitles'] is True and ydl_opts['writeautomaticsub'] is True
    assert ydl_opts['subtitleslangs'] == ['en', 'de']
    embed = [pp for pp in ydl_opts['postprocessors'] if pp['key'] == 'FFmpegEmbedSubtitle']
    assert embed == [{'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': False}]
    assert not any(pp['key'] == 'FFmpegSubtitlesConvertor' for pp in ydl_opts['postprocessors'])


def test_kept_subtitle_files_are_srt_except_for_webm(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'embed_subs': True, 'keep_sub_files': True, 'sub_langs': ''})
    keys = [pp['key'] for pp in ydl_opts['postprocessors']]
    assert ydl_opts['subtitleslangs'] == ['en']
    # converted before the embed step, which then leaves the files in place
    assert keys.index('FFmpegSubtitlesConvertor') < keys.index('FFmpegEmbedSubtitle')
    assert {'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': True} in ydl_opts['postprocessors']
    webm, _, _ = _opts_for(tmp_dir, {'embed_subs': True, 'keep_sub_files': True, 'container': 'webm'})
    assert not any(pp['key'] == 'FFmpegSubtitlesConvertor' for pp in webm['postprocessors'])


def test_audio_downloads_never_fetch_subtitles(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio', 'embed_subs': True, 'keep_sub_files': True})
    assert not ydl_opts.get('writesubtitles')
    assert not any('Subtitle' in pp['key'] for pp in ydl_opts['postprocessors'])


def test_every_download_reports_its_saved_files(tmp_dir):
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio'})
    assert len(ydl_opts['post_hooks']) == 1


@pytest.mark.parametrize('audio_format, ext', [('mp3', 'mp3'), ('aac', 'm4a'), ('opus', 'opus'), ('flac', 'flac')])
def test_audio_downloads_tell_yt_dlp_the_extension_they_end_with(tmp_dir, audio_format, ext):
    """So an earlier download's converted file counts as already there (a
    resumed or re-run job downloaded and converted everything again)."""
    ydl_opts, _, _ = _opts_for(tmp_dir, {'mode': 'audio', 'audio_format': audio_format})
    assert ydl_opts['final_ext'] == ext
    video_opts, _, _ = _opts_for(tmp_dir, {'mode': 'video'})
    assert 'final_ext' not in video_opts


def test_a_file_found_already_there_is_not_recorded_twice(tmp_dir):
    from mellow import analytics
    song = Path(tmp_dir) / 'T.mp3'
    song.write_bytes(b'x')
    info = {'title': 'T', 'id': 'abc', 'requested_downloads': [{'filepath': str(song)}]}  # no __real_download
    _opts_for(tmp_dir, {'mode': 'audio'}, info=info)
    assert len(analytics.get_history()) == 1          # not known yet: recorded
    _opts_for(tmp_dir, {'mode': 'audio'}, info=info)
    assert len(analytics.get_history()) == 1          # known and only found again: not a new download
    downloaded = {**info, 'requested_downloads': [{'filepath': str(song), '__real_download': True}]}
    _opts_for(tmp_dir, {'mode': 'audio'}, info=downloaded)
    assert len(analytics.get_history()) == 2          # really downloaded again: recorded


def test_a_clip_that_came_out_empty_is_an_error_and_removed(tmp_dir):
    """A site that doesn't give the video's length: a clip cut after the end
    was a 262-byte mp4 (a header, no media), reported as complete."""
    empty = Path(tmp_dir) / 'T.mp4'
    empty.write_bytes(b'\0' * 262)
    ydl = MagicMock()
    ydl.extract_info.return_value = {'title': 'T', 'id': 'abc', 'requested_downloads': [
        {'filepath': str(empty), '__real_download': True}]}
    ydl._download_retcode = 0
    cls = MagicMock()
    cls.return_value.__enter__.return_value = ydl
    events = []
    with patch('mellow.downloader.yt_dlp.YoutubeDL', cls), \
            patch('mellow.downloader.find_ffmpeg', return_value=FFMPEG):
        status = downloader.download_video('https://example.com/v.mp4', tmp_dir,
                                           {'start_time': '10:00', 'end_time': '10:30'}, events.append)
    assert status == 'error'
    assert events[-1]['status'] == 'error' and 'empty' in events[-1]['message']
    assert not empty.exists()
    # A real clip, however short, is kept
    small = Path(tmp_dir) / 'T.mp4'
    small.write_bytes(b'\0' * 4096)
    with patch('mellow.downloader.yt_dlp.YoutubeDL', cls), \
            patch('mellow.downloader.find_ffmpeg', return_value=FFMPEG):
        assert downloader.download_video('https://example.com/v.mp4', tmp_dir,
                                         {'start_time': '0:10', 'end_time': '0:11'}, events.append) == 'success'
    assert small.exists()
