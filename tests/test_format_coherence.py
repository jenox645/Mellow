"""What the user picks must be what gets downloaded, wherever the download
starts from: the Feed, a vault link, a vault sync, auto-sync or "sync all"."""
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

from mellow import config, downloader, jobs, server, vault


def _post_download(client, tmp_dir, **payload):
    with patch('mellow.downloader.download_video') as dl:
        r = client.post('/api/download', json={'url': 'https://youtu.be/x', 'output_dir': tmp_dir, **payload})
        assert r.status_code == 200
        assert jobs.manager.wait_idle(10)
    return dl.call_args[0][2]


def test_feed_audio_download_into_a_vault_stays_audio(client, tmp_dir):
    """The Feed's vault link downloads in library mode; sync_audio used to be
    dropped by /api/download, so an MP3 choice arrived as video."""
    opts = _post_download(client, tmp_dir, mode='library', sync_audio=True,
                          audio_format='flac', audio_quality='192')
    assert opts['mode'] == 'library'
    assert opts['sync_audio'] is True
    assert opts['audio_format'] == 'flac'
    assert opts['audio_quality'] == '192'


def test_audio_quality_defaults_to_config(client, tmp_dir):
    config.update_config(lambda c: c.__setitem__('default_audio_quality', '128'))
    assert _post_download(client, tmp_dir, mode='audio')['audio_quality'] == '128'


def _ydl_opts(tmp_dir, opts):
    ydl = MagicMock()
    ydl.extract_info.return_value = {'title': 'T', 'id': 'abc'}
    ydl._download_retcode = 0
    cls = MagicMock()
    cls.return_value.__enter__.return_value = ydl
    with patch('mellow.downloader.yt_dlp.YoutubeDL', cls), \
            patch('mellow.downloader.find_ffmpeg', return_value='/usr/bin/ffmpeg'):
        assert downloader.download_video('https://youtu.be/abc', tmp_dir, opts, lambda e: None) == 'success'
    return cls.call_args[0][0]


def test_audio_bitrate_reaches_the_converter(tmp_dir):
    for choice, expected in (('best', '0'), ('320', '320'), ('128', '128'), ('bogus', '0')):
        pps = _ydl_opts(tmp_dir, {'mode': 'audio', 'audio_format': 'mp3', 'audio_quality': choice})['postprocessors']
        assert pps[0]['key'] == 'FFmpegExtractAudio'
        assert pps[0]['preferredquality'] == expected, choice


def test_audio_library_sync_does_not_write_subtitles(tmp_dir):
    ydl_opts = _ydl_opts(tmp_dir, {'mode': 'library', 'sync_audio': True, 'embed_subs': True})
    assert 'writesubtitles' not in ydl_opts
    assert not any(p['key'] == 'FFmpegEmbedSubtitle' for p in ydl_opts['postprocessors'])


# ── vault folders remember and infer their format ─────────────────────────────

def _touch(folder, *names):
    for n in names:
        (Path(folder) / n).write_bytes(b'x')


def test_infer_format_from_folder_contents(tmp_dir):
    assert vault.infer_folder_format(tmp_dir) == {}
    _touch(tmp_dir, 'a.flac', 'b.flac', 'c.mp3', 'd.mp4', 'cover.jpg')
    assert vault.infer_folder_format(tmp_dir) == {'sync_audio': True, 'audio_format': 'flac'}


def test_infer_video_folder(tmp_dir):
    _touch(tmp_dir, 'a.mkv', 'b.mkv', 'c.m4a')
    assert vault.infer_folder_format(tmp_dir) == {'sync_audio': False, 'container': 'mkv'}


def test_sync_without_a_dialog_follows_the_folder_not_1080p_video(tmp_dir):
    """Auto-sync and "sync all" send no options. An MP3 folder with no library
    entry used to be synced as 1080p mp4 video."""
    _touch(tmp_dir, 'a.mp3', 'b.mp3')
    opts = vault.build_sync_opts({}, None, config.load_config(), tmp_dir)
    assert opts['sync_audio'] is True and opts['audio_format'] == 'mp3'


def test_precedence_request_then_saved_then_library(tmp_dir):
    lib = {'mode': 'VIDEO', 'quality': '720p', 'container': 'mkv', 'audio_format': 'mp3'}
    cfg = {'vault_sync_formats': {tmp_dir: {'sync_audio': True, 'audio_format': 'opus'}}}
    opts = vault.build_sync_opts({}, lib, cfg, tmp_dir)
    assert (opts['sync_audio'], opts['audio_format']) == (True, 'opus')
    opts = vault.build_sync_opts({'sync_audio': False, 'quality': '4k'}, lib, cfg, tmp_dir)
    assert (opts['sync_audio'], opts['quality']) == (False, '4k')
    opts = vault.build_sync_opts({}, lib, {}, tmp_dir)
    assert (opts['sync_audio'], opts['quality'], opts['container']) == (False, '720p', 'mkv')


def test_dialog_choice_is_remembered_for_auto_sync(client, tmp_dir):
    url = 'https://youtube.com/playlist?list=PLx'
    client.post('/api/vault/playlists', json={'path': tmp_dir, 'url': url})
    with patch('mellow.downloader.download_video') as dl:
        client.post('/api/vault/sync', json={'path': tmp_dir, 'sync_audio': True, 'audio_format': 'm4a'})
        assert jobs.manager.wait_idle(10)
        # Later, auto-sync / sync-all: no options in the request
        assert server._enqueue_vault_sync(tmp_dir) is not None
        assert jobs.manager.wait_idle(10)
    last_opts = dl.call_args[0][2]
    assert (last_opts['sync_audio'], last_opts['audio_format']) == (True, 'm4a')
    fmt = client.get('/api/vault/playlists?path=' + tmp_dir).get_json()['sync_format']
    assert fmt['sync_audio'] is True and fmt['audio_format'] == 'm4a'


def test_linking_from_the_feed_saves_the_format(client, tmp_dir):
    r = client.post('/api/vault/playlists', json={
        'path': tmp_dir, 'url': 'https://youtube.com/playlist?list=PLy',
        'sync_format': {'sync_audio': True, 'audio_format': 'opus', 'not_a_format_key': 1}})
    assert r.status_code == 200
    saved = config.load_config()['vault_sync_formats'][tmp_dir]
    assert saved == {'sync_audio': True, 'audio_format': 'opus'}


def test_library_entry_without_folder_gets_its_own_subfolder(client, tmp_dir):
    """An empty folder used to hide the entry from the Vault and send its
    syncs loose into the download folder."""
    config.update_config(lambda c: c.__setitem__('output_dir', tmp_dir))
    url = 'https://youtube.com/playlist?list=PLz'
    entry = client.post('/api/library', json={'name': 'Mix', 'url': url, 'folder': '',
                                               'folder_name': 'Mix', 'use_subfolder': False}).get_json()
    assert entry['folder'] == tmp_dir and entry['use_subfolder'] is True
    assert entry['folder_path'] == str(Path(tmp_dir) / 'Mix')
    assert url in config.load_config()['vault_playlists'][entry['folder_path']]


def test_library_entry_with_a_picked_folder_uses_it_as_is(client, tmp_dir):
    entry = client.post('/api/library', json={'name': 'Mix', 'url': 'https://pl', 'folder': tmp_dir,
                                               'folder_name': 'Mix', 'use_subfolder': False}).get_json()
    assert entry['folder_path'] == tmp_dir


# ── thumbnails ─────────────────────────────────────────────────────────────────

def test_dotted_title_finds_its_own_sidecar(tmp_dir):
    """"Episode.10.mp4" pairs with "Episode.10.jpg", never with "Episode.jpg"."""
    _touch(tmp_dir, 'Episode.10.mp4')
    (Path(tmp_dir) / 'Episode.10.jpg').write_bytes(b'right')
    (Path(tmp_dir) / 'Episode.jpg').write_bytes(b'wrong')
    assert vault.get_thumb_bytes(os.path.join(tmp_dir, 'Episode.10.mp4')) == (b'right', 'image/jpeg')


def test_missing_cover_is_not_retried_on_every_request(tmp_dir):
    _touch(tmp_dir, 'song.mp3')
    song = os.path.join(tmp_dir, 'song.mp3')
    failed = MagicMock(returncode=1)
    with patch('mellow.vault.find_ffmpeg', return_value='/usr/bin/ffmpeg'), \
            patch('mellow.vault.subprocess.run', return_value=failed) as run:
        assert vault.get_thumb_bytes(song) is None
        assert vault.get_thumb_bytes(song) is None
    assert run.call_count == 1
    # The audio path asks ffmpeg for the embedded cover (first video stream)
    assert '0:v:0' in run.call_args[0][0]


# ── network settings reach every yt-dlp call ───────────────────────────────────

def test_analyze_uses_proxy_and_force_ipv4(client):
    config.update_config(lambda c: c.update(proxy='socks5://127.0.0.1:9', force_ipv4=True))
    with patch('mellow.downloader.yt_dlp.YoutubeDL') as ydl_cls:
        ydl_cls.return_value.__enter__.return_value.extract_info.return_value = {'title': 'T'}
        client.post('/api/info', json={'url': 'https://youtu.be/x'})
        client.post('/api/playlist-items', json={'url': 'https://youtube.com/playlist?list=P'})
    for call in ydl_cls.call_args_list:
        opts = call[0][0]
        assert opts['proxy'] == 'socks5://127.0.0.1:9'
        assert opts['source_address'] == '0.0.0.0'
        assert opts['socket_timeout'] > 0
    assert ydl_cls.call_count == 2


def test_download_honours_force_ipv4(tmp_dir):
    assert _ydl_opts(tmp_dir, {'force_ipv4': True})['source_address'] == '0.0.0.0'
    assert 'source_address' not in _ydl_opts(tmp_dir, {})


# ── mirror sync ────────────────────────────────────────────────────────────────

def _mirror(folder, playlists):
    """playlists: url -> list of ids, or an Exception to raise."""
    def fake_cls(opts):
        ydl = MagicMock()

        def extract(url, download=False):
            result = playlists[url]
            if isinstance(result, Exception):
                raise result
            return {'entries': [{'id': i} for i in result]}
        ydl.extract_info.side_effect = extract
        cm = MagicMock()
        cm.__enter__.return_value = ydl
        return cm
    with patch('yt_dlp.YoutubeDL', side_effect=fake_cls):
        return vault.get_mirror_preview(folder, list(playlists))


def test_mirror_deletes_nothing_when_a_playlist_failed_to_load(tmp_dir):
    _touch(tmp_dir, 'kept [aaaaaaaaaaa].mp3', 'other [bbbbbbbbbbb].mp3')
    ok = _mirror(tmp_dir, {'pl1': ['aaaaaaaaaaa']})
    assert [f['video_id'] for f in ok['to_delete']] == ['bbbbbbbbbbb']
    # pl2 held bbbbbbbbbbb but could not be read: it must not be deleted
    risky = _mirror(tmp_dir, {'pl1': ['aaaaaaaaaaa'], 'pl2': RuntimeError('HTTP 403')})
    assert risky['to_delete'] == [] and risky['fetch_errors'] == ['pl2']


def _mirror_of(folder, **playlists):
    """A preview of whole flat entries, as yt-dlp lists them. playlists: name -> entries."""
    lists = [{'title': name, 'entries': entries} for name, entries in playlists.items()]
    links = [f'https://www.youtube.com/playlist?list={name}' if name.startswith('yt') else f'https://tunes.example/{name}'
             for name in playlists]
    with patch('mellow.vault._read_playlists', return_value=(lists, [])):
        return vault.get_mirror_preview(folder, links)


def test_mirror_says_why_another_sites_playlist_offers_no_deletions(tmp_dir):
    """Files are matched by YouTube id only: a file that left another site's playlist
    was never offered, and the preview said nothing about it."""
    tube = {'id': 'aaaaaaaaaaa', 'ie_key': 'Youtube', 'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa'}
    tune = {'id': '1', 'ie_key': 'Soundcloud', 'url': 'https://tunes.example/1'}
    # A podcast's, as yt-dlp lists it: no id, no site, and its own mark on the link
    episode = {'title': 'Episode 1', 'url': 'https://tunes.example/1.mp3#__youtubedl_smuggle=%7B%22force_videoid%22'}
    _touch(tmp_dir, 'left the playlist.mp3')
    for playlists in ({'set': [tune]}, {'feed': [episode]}, {'emptied': []}, {'yt': [tube], 'set': [tune]}):
        preview = _mirror_of(tmp_dir, **playlists)
        assert preview['to_delete'] == [] and preview['no_deletions_reason'] == 'not_youtube', playlists
    # A YouTube video in none of the playlists is offered as before: nothing to explain
    _touch(tmp_dir, 'gone [bbbbbbbbbbb].mp3')
    preview = _mirror_of(tmp_dir, yt=[tube], set=[tune])
    assert [f['name'] for f in preview['to_delete']] == ['gone [bbbbbbbbbbb].mp3']
    assert 'no_deletions_reason' not in preview


def test_mirror_of_youtube_playlists_answers_as_before(tmp_dir):
    tube = [{'id': c * 11, 'ie_key': 'Youtube', 'url': f'https://www.youtube.com/watch?v={c * 11}'} for c in 'ab']
    _touch(tmp_dir, 'one [aaaaaaaaaaa].mp3', 'two [bbbbbbbbbbb].mp3')
    same = {'to_delete': [], 'to_add_count': 0, 'unchanged_count': 2, 'playlist_count': 1,
            'playlist_ids_found': 2, 'fetch_errors': []}
    assert _mirror_of(tmp_dir, yt=tube) == same
    links = [{'id': v['id'], 'url': v['url']} for v in tube]       # a page of links to YouTube names no site
    assert _mirror_of(tmp_dir, page=links) == same
    assert _mirror_of(tmp_dir, yt=[]) == {**same, 'unchanged_count': 0, 'playlist_ids_found': 0}
    one_left = _mirror_of(tmp_dir, yt=tube[:1])
    assert [f['name'] for f in one_left.pop('to_delete')] == ['two [bbbbbbbbbbb].mp3']
    assert one_left == {'to_add_count': 0, 'unchanged_count': 1, 'playlist_count': 1,
                        'playlist_ids_found': 1, 'fetch_errors': []}


def test_mirror_finds_files_named_without_an_id(tmp_dir):
    """Default names are just the title; the id comes from the history."""
    from mellow import analytics
    song = Path(tmp_dir) / 'Some Song.mp3'
    song.write_bytes(b'x')
    analytics.record_download({'url': 'https://www.youtube.com/watch?v=ccccccccccc',
                               'title': 'Some Song', 'status': 'success', 'file_path': str(song)})
    preview = _mirror(tmp_dir, {'pl1': ['aaaaaaaaaaa']})
    assert [f['name'] for f in preview['to_delete']] == ['Some Song.mp3']
    preview = _mirror(tmp_dir, {'pl1': ['ccccccccccc']})
    assert preview['to_delete'] == [] and preview['unchanged_count'] == 1


def test_yt_dlp_parts_left_by_a_failed_item_are_not_media(tmp_dir):
    """A playlist run carries on past a failed item (ignoreerrors) and leaves its
    downloaded part behind: "Title.f399.mp4" is the video alone, no sound. It
    used to show in the vault as a video and count as downloaded."""
    _touch(tmp_dir, 'Song [dQw4w9WgXcQ].mp4', 'Broken [aaaaaaaaaaa].f399.mp4',
           'Broken [aaaaaaaaaaa].f251-drc.webm', 'Other.fhls-1080p.mp4', 'Live at the Fest.final.mp4')
    names = [f['name'] for f in vault.list_folder_files(tmp_dir)]
    assert names == ['Live at the Fest.final.mp4', 'Song [dQw4w9WgXcQ].mp4']
    assert vault.infer_folder_format(tmp_dir) == {'sync_audio': False, 'container': 'mp4'}
    # The archive isn't backfilled with the broken item, so the next sync finishes it
    vault.generate_archive(tmp_dir)
    archive = (Path(tmp_dir) / 'mellow_archive.txt').read_text(encoding="utf-8")
    assert 'dQw4w9WgXcQ' in archive and 'aaaaaaaaaaa' not in archive


def test_a_sync_drops_parts_nobody_finished_for_a_week(tmp_dir):
    """A part a sync can't finish (the video left the playlist, or stays
    private) used to sit there hidden for good, often the size of the video."""
    _touch(tmp_dir, 'Gone [aaaaaaaaaaa].f399.mp4', 'Fresh [bbbbbbbbbbb].f399.mp4', 'Song.mp4', 'notes.f399.txt')
    week_old = os.path.getmtime(Path(tmp_dir) / 'Song.mp4') - 8 * 86400
    for name in ('Gone [aaaaaaaaaaa].f399.mp4', 'Song.mp4', 'notes.f399.txt'):
        os.utime(Path(tmp_dir) / name, (week_old, week_old))
    m = jobs.JobManager()
    m._on_finished({'type': 'sync', 'sync_path': tmp_dir, 'report': None}, 'error')
    assert sorted(os.listdir(tmp_dir)) == ['Fresh [bbbbbbbbbbb].f399.mp4', 'Song.mp4', 'notes.f399.txt']


def test_a_title_that_looks_like_a_part_is_a_file(tmp_dir):
    """"Ferrari.f40.mp3" or "Cars.f1.flac" were hidden as yt-dlp parts, then
    deleted a week later. yt-dlp only leaves parts as mp4, webm or m4a."""
    names = ('Ferrari.f40.mp3', 'Cars.f1.flac', 'Ferrari F40.f40.opus', 'Broken [aaaaaaaaaaa].f399.mp4')
    _touch(tmp_dir, *names)
    assert [f['name'] for f in vault.list_folder_files(tmp_dir)] == ['Cars.f1.flac', 'Ferrari F40.f40.opus',
                                                                     'Ferrari.f40.mp3']
    week_old = os.path.getmtime(Path(tmp_dir) / names[0]) - 8 * 86400
    for name in names:
        os.utime(Path(tmp_dir) / name, (week_old, week_old))
    vault.clean_stale_parts(tmp_dir, 7 * 86400)
    assert sorted(os.listdir(tmp_dir)) == sorted(names[:3])


def test_a_downloaded_file_named_like_a_part_is_never_deleted(tmp_dir):
    """A video titled "Turbo.f150" saved as "Turbo.f150.mp4": the history knows it."""
    from mellow import analytics
    _touch(tmp_dir, 'Turbo.f150.mp4', 'Left [bbbbbbbbbbb].f137.mp4')
    analytics.record_download({'url': 'https://youtu.be/ccccccccccc', 'title': 'Turbo.f150', 'status': 'success',
                               'file_path': str(Path(tmp_dir) / 'Turbo.f150.mp4')})
    week_old = os.path.getmtime(Path(tmp_dir) / 'Turbo.f150.mp4') - 8 * 86400
    for name in os.listdir(tmp_dir):
        os.utime(Path(tmp_dir) / name, (week_old, week_old))
    assert vault.clean_stale_parts(tmp_dir, 7 * 86400) == 1
    assert os.listdir(tmp_dir) == ['Turbo.f150.mp4']


def test_pruning_the_archive_keeps_files_named_by_their_title(tmp_dir):
    """GENERATE ARCHIVE FILE (prune) dropped the entry of every file without an
    [id] in its name (the default "%(title)s" template): the next sync
    downloaded the whole playlist again."""
    from mellow import analytics
    _touch(tmp_dir, 'Some Song.mp3', 'Tagged [ddddddddddd].mp3')
    analytics.record_download({'url': 'https://www.youtube.com/watch?v=ccccccccccc', 'title': 'Some Song',
                               'status': 'success', 'file_path': str(Path(tmp_dir) / 'Some Song.mp3')})
    (Path(tmp_dir) / 'mellow_archive.txt').write_text(
        'youtube ccccccccccc\nyoutube ddddddddddd\nyoutube eeeeeeeeeee\n', encoding='utf-8')
    result = vault.generate_archive(tmp_dir, prune=True)
    lines = set((Path(tmp_dir) / 'mellow_archive.txt').read_text(encoding="utf-8").split('\n')) - {''}
    assert lines == {'youtube ccccccccccc', 'youtube ddddddddddd'}       # the gone one is pruned
    assert result['pruned'] == 1


def test_a_title_named_file_is_backfilled_into_a_new_archive(tmp_dir):
    from mellow import analytics
    _touch(tmp_dir, 'Some Song.mp3')
    analytics.record_download({'url': 'https://www.youtube.com/playlist?list=PLx', 'video_id': 'ccccccccccc',
                               'title': 'Some Song', 'status': 'success',
                               'file_path': str(Path(tmp_dir) / 'Some Song.mp3')})
    vault.generate_archive(tmp_dir)
    assert 'youtube ccccccccccc' in (Path(tmp_dir) / 'mellow_archive.txt').read_text(encoding="utf-8")


def test_file_thumbnails_come_from_sidecars_then_history(tmp_dir):
    from mellow import analytics
    analytics.init_db()
    _touch(tmp_dir, 'a.mp4', 'a.jpg', 'b.mp4', 'c.mp4')
    folder = Path(tmp_dir)
    analytics.record_download({'url': 'https://youtu.be/b', 'file_path': str(folder / 'b.mp4'),
                               'thumbnail_url': 'https://i.ytimg.com/b.jpg'})
    analytics.record_download({'url': 'https://youtu.be/c', 'file_path': str(folder / 'c.mp4')})
    thumbs = vault.resolve_file_thumbs([str(folder / n) for n in ('a.mp4', 'b.mp4', 'c.mp4')], analytics.get_conn)
    assert thumbs[str(folder / 'a.mp4')].startswith('/api/vault/thumb?path=') and 'a.jpg' in thumbs[str(folder / 'a.mp4')]
    assert thumbs[str(folder / 'b.mp4')] == 'https://i.ytimg.com/b.jpg'
    assert str(folder / 'c.mp4') not in thumbs
