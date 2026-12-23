import os
from unittest.mock import patch

import pytest


def test_vault_list_empty(client):
    r = client.get('/api/vault')
    assert r.status_code == 200
    assert 'folders' in r.get_json()


def test_vault_watch_add_remove(client, tmp_dir):
    r = client.post('/api/vault/watch', json={'path': tmp_dir})
    assert r.status_code == 200
    r2 = client.get('/api/vault/watch')
    data2 = r2.get_json()
    folders2 = data2.get('folders', data2.get('watched_folders', []))
    assert tmp_dir in folders2
    client.delete('/api/vault/watch', json={'path': tmp_dir})
    r3 = client.get('/api/vault/watch')
    data3 = r3.get_json()
    folders3 = data3.get('folders', data3.get('watched_folders', []))
    assert tmp_dir not in folders3


def test_vault_folder_list_files(client, tmp_dir):
    fpath = os.path.join(tmp_dir, 'test.mp4')
    open(fpath, 'w', encoding="utf-8").close()
    r = client.get('/api/vault/folder?path=' + tmp_dir)
    assert r.status_code == 200
    files = r.get_json().get('files', [])
    assert any(f['name'] == 'test.mp4' for f in files)


def test_vault_playlists_crud(client, tmp_dir):
    url = 'https://youtube.com/playlist?list=TEST'
    r = client.post('/api/vault/playlists', json={'path': tmp_dir, 'url': url})
    assert r.status_code == 200
    r2 = client.get('/api/vault/playlists?path=' + tmp_dir)
    assert url in r2.get_json().get('playlists', [])
    client.delete('/api/vault/playlists', json={'path': tmp_dir, 'url': url})
    r3 = client.get('/api/vault/playlists?path=' + tmp_dir)
    assert url not in r3.get_json().get('playlists', [])


def test_vault_play_files_opens(client, tmp_dir):
    fpath = os.path.join(tmp_dir, 'test.mp4')
    open(fpath, 'w', encoding="utf-8").close()
    with patch('mellow.desktop.open_file') as mock_open:
        with patch('subprocess.Popen') as mock_popen:
            r = client.post('/api/vault/play-files', json={'paths': [fpath]})
            assert r.status_code == 200
            data = r.get_json()
            assert data.get('status') == 'ok'
            # Either VLC was launched directly or _open_file was used for m3u fallback
            launched = mock_open.called or mock_popen.called
            assert launched, "Expected either _open_file or subprocess.Popen to be called"


def test_vault_thumb_unicode_filename(client, tmp_dir):
    """Thumb endpoint must handle filenames with ⧸, ＂ and Japanese characters."""
    # The lookalikes yt-dlp's windows_filenames writes in place of / and " —
    # a plain ASCII quote is not a legal filename character on Windows.
    tricky = '「天使のテーゼ」⧸Zankoku na Tenshi no Te-ze ＂Thesis＂.mp4'
    vpath = os.path.join(tmp_dir, tricky)
    jpath = os.path.join(tmp_dir, tricky.replace('.mp4', '.jpg'))
    open(vpath, 'w', encoding="utf-8").close()
    # Create a minimal valid JPEG (smallest valid JPEG bytes)
    jpeg_bytes = bytes([
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
        0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xD9,
    ])
    open(jpath, 'wb').write(jpeg_bytes)
    from urllib.parse import quote
    r = client.get('/api/vault/thumb?path=' + quote(vpath))
    assert r.status_code == 200
    assert r.content_type.startswith('image/')


def test_vault_play_files_empty(client):
    r = client.post('/api/vault/play-files', json={'paths': []})
    assert r.status_code == 400


def test_vault_sync_requires_playlist(client, tmp_dir):
    r = client.post('/api/vault/sync', json={'path': tmp_dir, 'mode': 'add'})
    assert r.status_code in (400, 404)


def _record_file(path):
    from mellow import analytics
    analytics.record_download({'url': 'https://youtu.be/dQw4w9WgXcQ', 'title': 'x',
                               'file_path': str(path), 'status': 'success'})


def _history_paths():
    from mellow import analytics
    return [r['file_path'] for r in analytics.get_history(100)]


def test_vault_delete_file_removes_sidecar_and_history(client, tmp_dir):
    from pathlib import Path
    media = Path(tmp_dir) / 'Episode.10.mp4'
    media.write_bytes(b'x')
    (Path(tmp_dir) / 'Episode.10.jpg').write_bytes(b'j')
    _record_file(media)
    r = client.delete('/api/vault/file', json={'path': str(media)})
    assert r.get_json() == {'ok': True}
    assert sorted(p.name for p in Path(tmp_dir).iterdir()) == []
    assert _history_paths() == []


@pytest.mark.parametrize('first, then', [('mp3', 'mp4'), ('mp4', 'mp3')])
@pytest.mark.parametrize('mirror', [False, True], ids=['delete', 'mirror'])
def test_what_two_files_share_goes_with_the_last_one(client, tmp_dir, first, then, mirror):
    """A song as video and as MP3: deleting one also deleted the other's picture, subtitles and lyrics."""
    from pathlib import Path
    folder = Path(tmp_dir)
    shared = ['Song.en.srt', 'Song.jpg', 'Song.lrc']
    # Not the same name: another song's file, and what a failed merge left of the video
    others = ['Song 2.jpg', 'Song 2.mp3', 'Song.f399.mp4']
    for name in ['Song.mp3', 'Song.mp4', *shared, *others]:
        (folder / name).write_bytes(b'x')
    client.post('/api/vault/playlists', json={'path': tmp_dir, 'url': 'https://youtube.com/playlist?list=P'})

    def delete(ext):
        path = str(folder / f'Song.{ext}')
        if mirror:
            r = client.post('/api/vault/mirror-confirm', json={'path': tmp_dir, 'paths': [path]})
            assert r.get_json() == {'deleted': 1, 'errors': []}
        else:
            assert client.delete('/api/vault/file', json={'path': path}).get_json() == {'ok': True}
        return sorted(p.name for p in folder.iterdir())

    assert delete(first) == sorted([f'Song.{then}', *shared, *others])
    assert delete(then) == sorted(others)


def test_vault_mirror_delete_also_forgets_history(client, tmp_dir):
    """Mirror mode left the history rows behind, so analyzing the video again
    still said "you already have this" for a deleted file."""
    from pathlib import Path
    media = Path(tmp_dir) / 'Gone [dQw4w9WgXcQ].mp3'
    media.write_bytes(b'x')
    _record_file(media)
    client.post('/api/vault/playlists', json={'path': tmp_dir, 'url': 'https://youtube.com/playlist?list=P'})
    r = client.post('/api/vault/mirror-confirm', json={'path': tmp_dir, 'paths': [str(media)]})
    assert r.get_json() == {'deleted': 1, 'errors': []}
    assert not media.exists()
    assert _history_paths() == []


def test_vault_folders_report_their_linked_playlists(client, tmp_path):
    """The folder view offered SYNC NOW only after a first sync; a folder
    with linked playlists needs to say so from the start."""
    from mellow.config import update_config
    root = tmp_path / 'dl'
    (root / 'Mix').mkdir(parents=True)
    (root / 'Plain').mkdir()
    update_config(lambda c: c.update(output_dir=str(root)))
    client.post('/api/vault/playlists', json={'path': str(root / 'Mix'), 'url': 'https://youtube.com/playlist?list=M'})
    folders = {f['name']: f for f in client.get('/api/vault').get_json()['folders']}
    assert folders['Mix']['playlist_count'] == 1
    assert folders['Plain']['playlist_count'] == 0


def test_retry_item_downloads_into_the_folder_in_its_format(client, tmp_dir):
    """A failed item retried from the sync report comes back as the folder's
    format (here MP3), not with the Feed defaults."""
    from unittest.mock import patch

    from mellow import jobs
    client.post('/api/vault/playlists', json={'path': tmp_dir, 'url': 'https://youtube.com/playlist?list=P',
                                              'sync_format': {'sync_audio': True, 'audio_format': 'mp3'}})
    with patch('mellow.downloader.download_video') as dl:
        r = client.post('/api/vault/retry-item', json={'path': tmp_dir, 'url': 'https://youtu.be/aaaaaaaaaaa'})
        assert r.status_code == 200
        assert jobs.manager.wait_idle(10)
    url, out, opts = dl.call_args[0][:3]
    assert (url, out) == ('https://youtu.be/aaaaaaaaaaa', tmp_dir)
    assert opts['mode'] == 'library' and opts['sync_audio'] is True and opts['audio_format'] == 'mp3'


def test_deleting_a_video_takes_its_subtitle_files_but_no_one_elses(tmp_path):
    from mellow import vault
    tmp_path = tmp_path / 'folder'
    tmp_path.mkdir()
    names = ['Song.mp4', 'Song.jpg', 'Song.en.srt', 'Song.pt-BR.vtt', 'Song.srt',
             'Song.part2.mp4', 'Song.part2.en.srt',     # another video's
             'Song.live.mp4', 'Song.live.srt',          # "live" is that video, not a language
             'Other.en.srt']
    for n in names:
        (tmp_path / n).write_bytes(b'x')
    vault.delete_media_file(tmp_path / 'Song.mp4')
    left = sorted(p.name for p in tmp_path.iterdir())
    assert left == ['Other.en.srt', 'Song.live.mp4', 'Song.live.srt', 'Song.part2.en.srt', 'Song.part2.mp4']
