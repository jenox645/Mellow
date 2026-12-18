import json
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from mellow import jobs, vault
from mellow.jobs import _sync_plan as real_sync_plan  # conftest switches it off in unit tests


def _make_manager(events):
    m = jobs.JobManager()
    m._push = events.append
    return m


def test_single_complete_for_multi_url_job():
    """Multi-URL job should only fire complete once (on the final URL)."""
    events = []

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        cb({'status': 'downloading', 'pct': 50})
        cb({'status': 'complete', 'title': url})
        return 'success'

    with tempfile.TemporaryDirectory() as tmp:
        job = {
            'id': 'test',
            'type': 'feed',
            'label': 'test',
            'url': 'https://youtu.be/a',
            'multi_urls': ['https://youtu.be/a', 'https://youtu.be/b', 'https://youtu.be/c'],
            'output_dir': tmp,
            'opts': {},
            'library_id': None,
            'status': 'active',
        }
        with patch('mellow.downloader.download_video', side_effect=fake_dl):
            assert _make_manager(events).run_job(job) == 'complete'

    complete_events = [e for e in events if e.get('status') == 'complete']
    assert len(complete_events) == 1, f"Expected 1 complete, got {len(complete_events)}"
    # Events must be attributable when multiple downloads run concurrently
    assert complete_events[0].get('job_id') == 'test'


def test_sleep_interval_default_is_zero():
    from mellow.config import load_config
    cfg = load_config()
    assert cfg.get('sleep_interval', 0) == 0, "sleep_interval default must be 0 for speed"


def test_run_job_cancelled_mid_loop():
    """If cancelled after first URL, remaining URLs are skipped."""
    called = []
    events = []

    def fake_dl_cancel(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        called.append(url)
        # Cancel arrives mid-download: the per-job event gets set
        if cancel_event is not None:
            cancel_event.set()
        cb({'status': 'cancelled'})
        return 'cancelled'

    with tempfile.TemporaryDirectory() as tmp:
        job = {
            'id': 'test2',
            'type': 'feed',
            'label': 'test2',
            'url': 'https://youtu.be/a',
            'multi_urls': ['https://youtu.be/a', 'https://youtu.be/b'],
            'output_dir': tmp,
            'opts': {},
            'library_id': None,
            'status': 'active',
        }
        with patch('mellow.downloader.download_video', side_effect=fake_dl_cancel):
            assert _make_manager(events).run_job(job) == 'cancelled'

    assert len(called) == 1, f"Should stop after cancel, but called: {called}"


def test_reorder_moves_queued_job():
    m = jobs.JobManager()
    m._push = lambda e: None
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(jobs, 'QUEUE_STATE_PATH', jobs.Path(tmp) / 'queue.json'):
        a = m.enqueue('https://youtu.be/a', tmp, {})
        b = m.enqueue('https://youtu.be/b', tmp, {})
        c = m.enqueue('https://youtu.be/c', tmp, {})
        assert [j['id'] for j in m._pending] == [a['id'], b['id'], c['id']]
        assert m.reorder(c['id'], 0)
        assert [j['id'] for j in m._pending] == [c['id'], a['id'], b['id']]
        # Cancelling a queued job removes it from the pending order
        m.cancel(b['id'])
        assert [j['id'] for j in m._pending] == [c['id'], a['id']]


def test_cancelled_before_start_never_runs():
    m = jobs.JobManager()
    m._push = lambda e: None
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(jobs, 'QUEUE_STATE_PATH', jobs.Path(tmp) / 'queue.json'):
        job = m.enqueue('https://youtu.be/a', tmp, {})
        m.cancel(job['id'])
        assert job['status'] == 'cancelled'
        assert job not in m._pending


def test_a_queued_or_scheduled_job_cancelled_still_ends_in_one_terminal_event():
    """Every job ends in exactly one terminal event: a LATER job cancelled in
    the Queue sent none, and the Feed's list kept waiting on it."""
    events = []
    m = _make_manager(events)
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(jobs, 'QUEUE_STATE_PATH', jobs.Path(tmp) / 'queue.json'):
        later = m.enqueue('https://youtu.be/a', tmp, {}, not_before=jobs.time.time() + 3600)
        m.cancel(later['id'])
        m.cancel(later['id'])   # twice: still one
    ends = [e for e in events if e.get('status') in ('complete', 'error', 'cancelled')]
    assert [(e['status'], e['job_id'], e['quiet']) for e in ends] == [('cancelled', later['id'], True)]


def test_configured_workers_clamped():
    with patch('mellow.jobs.load_config', return_value={'download_workers': 99}):
        assert jobs.configured_workers() == jobs.MAX_DOWNLOAD_WORKERS
    with patch('mellow.jobs.load_config', return_value={'download_workers': 0}):
        assert jobs.configured_workers() == 1
    with patch('mellow.jobs.load_config', return_value={'download_workers': 'garbage'}):
        assert jobs.configured_workers() == 1


def test_worker_pool_respects_limit():
    """With download_workers=2, two jobs run concurrently, the third waits."""
    started = threading.Semaphore(0)
    release = threading.Event()
    peak = {'n': 0, 'cur': 0}
    lock = threading.Lock()

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        with lock:
            peak['cur'] += 1
            peak['n'] = max(peak['n'], peak['cur'])
        started.release()
        release.wait(timeout=10)
        with lock:
            peak['cur'] -= 1
        return 'success'

    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(jobs, 'QUEUE_STATE_PATH', jobs.Path(tmp) / 'queue.json'), \
            patch('mellow.jobs.load_config', return_value={'download_workers': 2}), \
            patch('mellow.downloader.download_video', side_effect=fake_dl):
        m = jobs.JobManager()
        m.start(lambda e: None)
        for i in range(3):
            m.enqueue(f'https://youtu.be/{i}', tmp, {})
        # Wait for exactly two to start; the third must be gated
        assert started.acquire(timeout=10) and started.acquire(timeout=10)
        assert not started.acquire(timeout=0.5), "third job started despite limit=2"
        release.set()
        assert started.acquire(timeout=10), "third job never started after slots freed"
        assert peak['n'] == 2
        # Let the workers save the queue before its folder is deleted (Windows
        # can't remove a folder while a save's temp file is being created in it)
        assert m.wait_idle(10)


def _multi_job(tmp, urls, job_id='multi', job_type='sync', library_id=None):
    return {
        'id': job_id, 'type': job_type, 'label': 'Sync — Music (2 playlist(s))',
        'url': urls[0], 'multi_urls': urls, 'output_dir': tmp, 'opts': {},
        'library_id': library_id, 'status': 'active',
        'cancel_event': threading.Event(),
    }


def _fake_dl_failing(failing):
    """Downloader stand-in: URLs in `failing` end in error, the rest complete."""
    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        cb({'status': 'starting', 'url': url})
        if url in failing:
            cb({'status': 'error', 'message': f'ERROR: {url} is private', 'url': url})
            return 'error'
        cb({'status': 'item_done', 'title': url, 'video_id': url[-1]})
        cb({'status': 'complete', 'title': url})
        return 'success'
    return fake_dl


def _terminal(events):
    return [e for e in events if e.get('status') in ('complete', 'error', 'cancelled')]


def test_multi_url_job_first_playlist_failing_ends_in_one_complete():
    """A failed first playlist used to push `error` mid-job (UI showed the
    sync as failed, then as running again)."""
    events = []
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    with tempfile.TemporaryDirectory() as tmp, \
            patch('mellow.downloader.download_video', side_effect=_fake_dl_failing({urls[0]})):
        assert _make_manager(events).run_job(_multi_job(tmp, urls)) == 'complete'
    terminal = _terminal(events)
    assert [e['status'] for e in terminal] == ['complete']
    assert '1 of 2' in terminal[0]['warning']
    assert events[-1] is terminal[0], 'the terminal event must be the last one'
    failed = [e for e in events if e.get('status') == 'item_failed']
    assert [e['url'] for e in failed] == [urls[0]]
    assert 'private' in failed[0]['message']


def test_multi_url_job_last_playlist_failing_is_not_reported_as_error():
    """The job counts as complete, so the UI must not be told it failed."""
    events = []
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    with tempfile.TemporaryDirectory() as tmp, \
            patch('mellow.downloader.download_video', side_effect=_fake_dl_failing({urls[1]})):
        assert _make_manager(events).run_job(_multi_job(tmp, urls)) == 'complete'
    assert [e['status'] for e in _terminal(events)] == ['complete']


def test_multi_url_job_all_failing_ends_in_one_error():
    events = []
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    with tempfile.TemporaryDirectory() as tmp, \
            patch('mellow.downloader.download_video', side_effect=_fake_dl_failing(set(urls))):
        assert _make_manager(events).run_job(_multi_job(tmp, urls)) == 'failed'
    terminal = _terminal(events)
    assert [e['status'] for e in terminal] == ['error']
    assert terminal[0]['url'] == urls[1]  # retry target
    assert terminal[0]['job_id'] == 'multi'


def test_job_whose_downloader_sent_no_terminal_event_still_gets_one():
    """The UI has no timeout: a job must always end in a terminal event."""
    events = []
    with tempfile.TemporaryDirectory() as tmp, \
            patch('mellow.downloader.download_video', return_value='success'):
        m = _make_manager(events)
        assert m.run_job(_multi_job(tmp, ['https://youtu.be/a'], job_type='feed')) == 'complete'
    assert [e['status'] for e in _terminal(events)] == ['complete']


def test_library_last_synced_is_stamped_on_completion_only():
    from mellow import analytics
    analytics.upsert_library_entry({'id': 'lib1', 'name': 'L', 'url': 'https://x/pl'})
    m = _make_manager([])

    def last_synced():
        return next(e for e in analytics.get_library_entries() if e['id'] == 'lib1')['last_synced']

    job = {'type': 'sync', 'library_id': 'lib1', 'counts': {}}
    m._on_finished(job, 'failed')
    assert last_synced() is None
    m._on_finished(job, 'complete')
    assert last_synced() is not None


def test_failed_link_that_reported_its_own_items_is_not_counted_twice():
    """Library runs log each failure as item_failed already; the job summary
    must not add a second one for the same link."""
    events = []
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        if url == urls[0]:
            cb({'status': 'item_failed', 'reason': 'error', 'message': 'HTTP Error 404'})
            cb({'status': 'error', 'message': 'HTTP Error 404', 'url': url})
            return 'error'
        cb({'status': 'complete', 'title': url})
        return 'success'

    with tempfile.TemporaryDirectory() as tmp, patch('mellow.downloader.download_video', side_effect=fake_dl):
        assert _make_manager(events).run_job(_multi_job(tmp, urls)) == 'complete'
    assert len([e for e in events if e['status'] == 'item_failed']) == 1
    assert '1 of 2' in _terminal(events)[0]['warning']


def test_download_running_at_exit_is_offered_again():
    """Only queued jobs were saved: the download in progress when the app
    closed was lost. It is saved (first), and dropped once it finishes."""
    import json
    started, release = threading.Event(), threading.Event()

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        started.set()
        release.wait(timeout=10)
        return 'success'

    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(jobs, 'QUEUE_STATE_PATH', jobs.Path(tmp) / 'queue.json'), \
            patch('mellow.jobs.load_config', return_value={'download_workers': 1}), \
            patch('mellow.downloader.download_video', side_effect=fake_dl):
        m = jobs.JobManager()
        m.start(lambda e: None)
        running = m.enqueue('https://youtu.be/running', tmp, {})
        assert started.wait(10)
        queued = m.enqueue('https://youtu.be/queued', tmp, {})
        saved = json.loads(jobs.QUEUE_STATE_PATH.read_text(encoding="utf-8"))
        assert [j['id'] for j in saved] == [running['id'], queued['id']]
        assert jobs.JobManager().restorable[0]['url'] == 'https://youtu.be/running'
        # The running job's first start is saved with it (a resumed job knows its own files)
        assert isinstance(saved[0]['opts']['started_at'], float) and 'started_at' not in saved[1]['opts']
        release.set()
        assert m.wait_idle(10)
        assert not jobs.QUEUE_STATE_PATH.exists()


def test_retry_uses_the_failed_jobs_options_and_folder(client, tmp_path):
    """Retrying an item of an MP3 playlist re-downloaded it with the Feed
    defaults (video)."""
    from mellow import jobs as jobs_mod
    audio_opts = {'mode': 'library', 'sync_audio': True, 'audio_format': 'mp3'}
    with patch('mellow.downloader.download_video', return_value='success') as dl:
        job = jobs_mod.manager.enqueue('https://youtube.com/playlist?list=P', str(tmp_path), audio_opts,
                                       'lib1', job_type='sync', label='Sync — Music', sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
        r = client.post(f"/api/queue/{job['id']}/retry", json={'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa'})
        assert r.status_code == 200
        assert jobs_mod.manager.wait_idle(10)
    url, out, opts = dl.call_args[0][:3]
    assert url == 'https://www.youtube.com/watch?v=aaaaaaaaaaa' and out == str(tmp_path)
    assert opts['sync_audio'] is True and opts['audio_format'] == 'mp3'
    retried = next(j for j in jobs_mod.manager.status()['jobs'] if j['id'] == r.get_json()['job_id'])
    assert retried['type'] == 'feed' and retried.get('sync_path') is None  # not a sync: no sync stamp


def test_retry_of_an_unknown_job_is_a_404(client):
    r = client.post('/api/queue/nope/retry', json={'url': 'https://youtu.be/x'})
    assert r.status_code == 404


def test_retrying_a_whole_job_reruns_it_as_it_was(client, tmp_path):
    """A failed sync retried from the job list is a sync again, all its links."""
    from mellow import jobs as jobs_mod
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    with patch('mellow.downloader.download_video', return_value='error') as dl:
        job = jobs_mod.manager.enqueue(urls[0], str(tmp_path), {'mode': 'library'}, 'lib1',
                                       job_type='sync', label='Sync — Mix', multi_urls=urls,
                                       sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
        r = client.post(f"/api/queue/{job['id']}/retry", json={})
        assert jobs_mod.manager.wait_idle(10)
    assert [c[0][0] for c in dl.call_args_list] == urls + urls
    again = next(j for j in jobs_mod.manager.status()['jobs'] if j['id'] == r.get_json()['job_id'])
    assert (again['type'], again['sync_path'], again['label']) == ('sync', str(tmp_path), 'Sync — Mix')


def test_scheduled_job_waits_for_its_time_and_start_now_runs_it(tmp_path):
    import time as _time
    ran = threading.Event()

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        ran.set()
        return 'success'

    with patch.object(jobs, 'QUEUE_STATE_PATH', tmp_path / 'queue.json'), \
            patch('mellow.downloader.download_video', side_effect=fake_dl):
        m = jobs.JobManager()
        m.start(lambda e: None)
        later = m.enqueue('https://youtu.be/later', str(tmp_path), {}, not_before=_time.time() + 3600)
        assert not ran.wait(1), 'a job scheduled for later ran right away'
        assert later['status'] == 'queued'
        now = m.enqueue('https://youtu.be/now', str(tmp_path), {})
        assert ran.wait(10), 'a scheduled job held up the one queued after it'
        assert m.wait_idle(10) and now['status'] == 'complete' and later['status'] == 'queued'
        assert m.start_now(later['id'])
        assert m.wait_idle(10) and later['status'] == 'complete'
        assert not m.start_now(later['id'])


def test_download_for_later_is_held_until_the_configured_time(client, tmp_dir):
    from mellow import jobs as jobs_mod
    client.post('/api/config', json={'schedule_start': '03:30'})
    with patch('mellow.downloader.download_video') as dl:
        data = client.post('/api/download', json={'url': 'https://youtu.be/x', 'output_dir': tmp_dir,
                                                  'scheduled': True}).get_json()
        assert data['status'] == 'scheduled'
        job = next(j for j in jobs_mod.manager.status()['jobs'] if j['id'] == data['job_id'])
        assert job['not_before'] == data['not_before'] == jobs_mod.next_time_of_day('03:30')
        assert jobs_mod.manager.wait_idle(5)
        dl.assert_not_called()
        jobs_mod.manager.cancel(data['job_id'])


def test_queue_finished_reports_the_jobs_that_downloaded_something(tmp_path):
    finished = []
    done_event = threading.Event()

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        if 'nothing' not in url:
            cb({'status': 'item_done', 'title': url})
        cb({'status': 'complete', 'title': url})
        return 'success'

    def on_idle(done):
        finished.append([j['url'] for j in done])
        done_event.set()

    with patch.object(jobs, 'QUEUE_STATE_PATH', tmp_path / 'queue.json'), \
            patch('mellow.downloader.download_video', side_effect=fake_dl):
        m = jobs.JobManager()
        for url in ('https://youtu.be/a', 'https://youtu.be/nothing', 'https://youtu.be/b'):
            m.enqueue(url, str(tmp_path), {})
        m.start(lambda e: None, on_idle=on_idle)
        assert done_event.wait(10)
    assert finished == [['https://youtu.be/a', 'https://youtu.be/b']]


def test_queue_finished_opens_the_folder_when_configured(client, tmp_dir):
    from mellow import server
    client.post('/api/config', json={'on_queue_done': 'open_folder'})
    events = []
    with patch('mellow.desktop.show_in_folder') as show, \
            patch('mellow.server._push_progress', side_effect=events.append):
        server._queue_finished([{'output_dir': tmp_dir}])
    show.assert_called_once_with(tmp_dir, bring_forward=False)   # not in front of whatever is open
    assert events == [{'status': 'queue_done', 'count': 1, 'folders': [tmp_dir]}]
    client.post('/api/config', json={'on_queue_done': 'nothing'})
    with patch('mellow.desktop.show_in_folder') as show, patch('mellow.server._push_progress'):
        server._queue_finished([{'output_dir': tmp_dir}])
    show.assert_not_called()


def test_scheduled_job_starts_by_itself_when_due(tmp_path):
    import time as _time
    started_at = []

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        started_at.append(_time.time())
        return 'success'

    with patch.object(jobs, 'QUEUE_STATE_PATH', tmp_path / 'queue.json'), \
            patch('mellow.downloader.download_video', side_effect=fake_dl):
        m = jobs.JobManager()
        m.start(lambda e: None)
        due = _time.time() + 1.0
        job = m.enqueue('https://youtu.be/x', str(tmp_path), {}, not_before=due)
        for _ in range(60):
            if job['status'] == 'complete':
                break
            _time.sleep(0.1)
    assert job['status'] == 'complete'
    assert due <= started_at[0] < due + 1.0, 'should start right when due, not a poll interval later'


def test_sync_report_records_what_a_sync_did(client, tmp_path):
    """Added titles, failures with their reason, items the archive already
    had and items skipped as Shorts/live — per folder, whatever the outcome."""
    from mellow import jobs as jobs_mod
    pushed = []

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        cb({'status': 'item_skipped', 'reason': 'archive'})
        cb({'status': 'item_skipped', 'reason': 'archive'})
        cb({'status': 'item_skipped', 'reason': 'filtered', 'title': 'A Short'})
        cb({'status': 'item_done', 'title': 'New Song'})
        cb({'status': 'item_failed', 'reason': 'error', 'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa',
            'message': 'ERROR: [youtube] aaaaaaaaaaa: Private video. Sign in if you have access'})
        cb({'status': 'complete', 'title': 'Mix'})
        return 'success'

    with patch('mellow.downloader.download_video', side_effect=fake_dl), \
            patch.object(jobs_mod.manager, '_push', side_effect=pushed.append):
        jobs_mod.manager.enqueue('https://youtube.com/playlist?list=P', str(tmp_path), {'mode': 'library'},
                                 job_type='sync', label='Sync — Mix', sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
    assert not [e for e in pushed if e['status'] == 'item_skipped'], 'skips are report-only'
    report = client.get('/api/vault/sync-report', query_string={'path': str(tmp_path)}).get_json()['report']
    assert report['status'] == 'complete'
    assert report['added'] == ['New Song']
    assert report['archived'] == 2 and report['filtered'] == ['A Short']
    assert report['failed'][0]['url'].endswith('aaaaaaaaaaa')
    assert report['failed'][0]['hint']  # explained: private video


def test_failed_sync_still_leaves_a_report(client, tmp_path):
    from mellow import jobs as jobs_mod
    with patch('mellow.downloader.download_video', side_effect=lambda url, out, opts, cb, *a, **k: (
            cb({'status': 'error', 'message': 'ERROR: [youtube:tab] PLx: The playlist does not exist.'}),
            'error')[1]):
        jobs_mod.manager.enqueue('https://youtube.com/playlist?list=PLx', str(tmp_path), {'mode': 'library'},
                                 job_type='sync', label='Sync', sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
    report = client.get('/api/vault/sync-report', query_string={'path': str(tmp_path)}).get_json()['report']
    assert report['status'] == 'failed' and 'does not exist' in report['error']


def test_no_report_before_the_first_sync(client, tmp_path):
    assert client.get('/api/vault/sync-report', query_string={'path': str(tmp_path)}).get_json() == {'report': None}



def _sync_job(tmp, urls):
    return {'id': 'sync1', 'type': 'sync', 'label': 'Sync — Mix (1 playlist(s))', 'url': urls[0],
            'multi_urls': urls, 'output_dir': tmp, 'opts': {}, 'library_id': None, 'status': 'active'}


def _finishes(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
    cb({'status': 'complete', 'title': url})
    return 'success'


def test_a_sync_reads_its_playlists_first_and_ends_with_a_summary():
    """sync_plan before any download (the Queue lists it), sync_summary on complete."""
    events = []
    playlist = [{'id': f'v{i}', 'ie_key': 'Youtube', 'title': f'Song {i}'} for i in range(1, 5)]
    other = [playlist[1], {'id': 'v9', 'ie_key': 'Youtube', 'title': 'Song 9'}]

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        assert events[0]['status'] == 'sync_plan'      # announced before the run
        cb({'status': 'item_skipped', 'reason': 'archive'})
        cb({'status': 'item_done', 'video_id': 'v2', 'title': 'Song 2'})
        return _finishes(url, out, opts, cb)

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / 'mellow_archive.txt').write_text('youtube v1\nyoutube v3\n', encoding='utf-8')
        read = ([{'title': 'Mix', 'entries': playlist}, {'title': 'Other', 'entries': other}], ['https://x/dead'])
        with patch('mellow.jobs._sync_plan', real_sync_plan), \
                patch('mellow.vault._read_playlists', return_value=read), \
                patch('mellow.downloader.download_video', side_effect=fake_dl):
            assert _make_manager(events).run_job(_sync_job(tmp, ['https://x/a', 'https://x/dead'])) == 'complete'

    plan = events[0]
    assert plan['job_id'] == 'sync1' and plan['job_type'] == 'sync'
    # v2 is in both playlists: listed (and downloaded) once
    assert [i['id'] for i in plan['items']] == ['v2', 'v4', 'v9']
    assert [i['id'] for i in plan['have_items']] == ['v1', 'v3']
    assert (plan['total'], plan['have'], plan['new']) == (5, 2, 3)
    assert plan['failed_playlists'] == ['https://x/dead']
    complete = [e for e in events if e['status'] == 'complete'][0]
    # Summed over both playlist runs
    assert complete['sync_summary'] == {'new': 2, 'already': 2, 'failed': 0}


def test_a_sync_whose_playlist_cant_be_read_still_runs():
    events = []
    with tempfile.TemporaryDirectory() as tmp:
        with patch('mellow.jobs._sync_plan', real_sync_plan), \
                patch('mellow.vault._read_playlists', side_effect=RuntimeError('offline')), \
                patch('mellow.downloader.download_video', side_effect=_finishes):
            assert _make_manager(events).run_job(_sync_job(tmp, ['https://x/a'])) == 'complete'
        # Nothing could be read at all: no plan, the sync goes ahead
        with patch('mellow.vault._read_playlists', return_value=([], ['https://x/a'])):
            assert vault.sync_plan(tmp, ['https://x/a']) is None
    assert [e['status'] for e in events] == ['complete']


def test_skip_adds_to_a_queued_or_running_job_and_its_links_are_left_out():
    events, seen = [], []
    m = _make_manager(events)

    def fake_dl(url, out, opts, cb, lib_id=None, cancel_event=None, pause_event=None):
        seen.append(url)
        if url == 'https://x/a':
            assert m.skip('multi', ['https://x/c']) is job   # ✕ while the job runs
        return _finishes(url, out, opts, cb)

    with tempfile.TemporaryDirectory() as tmp:
        job = {'id': 'multi', 'type': 'feed', 'label': 'links', 'url': 'https://x/a',
               'multi_urls': ['https://x/a', 'https://x/b', 'https://x/c'], 'output_dir': tmp,
               'opts': {}, 'library_id': None, 'status': 'queued', 'cancel_event': threading.Event(),
               'counts': {'new': 0, 'errors': 0}}
        m._jobs.append(job)
        assert m.skip('multi', ['https://x/b', '']) is job        # while it waits
        assert m.skip('nope', ['https://x/b']) is None
        job['status'] = 'active'
        with patch('mellow.downloader.download_video', side_effect=fake_dl):
            assert m.run_job(job) == 'complete'
    assert seen == ['https://x/a']
    assert job['opts']['skip_items'] == ['https://x/b', 'https://x/c']
    assert 'https://x/b (removed from the queue)' in job['report']['filtered']
    job['status'] = 'complete'
    assert m.skip('multi', ['https://x/a']) is None           # over: nothing to skip


def test_the_skip_route(client):
    with patch.object(jobs.manager, 'skip', return_value=None):
        assert client.post('/api/queue/j1/skip', json={'items': ['a']}).status_code == 404
    with patch.object(jobs.manager, 'skip', return_value={'opts': {'skip_items': ['a']}}) as skip:
        r = client.post('/api/queue/j1/skip', json={'items': ['a']})
        assert r.status_code == 200 and r.get_json()['skipped'] == 1
        skip.assert_called_once_with('j1', ['a'])
    assert client.post('/api/queue/j1/skip', json={'items': []}).status_code == 400


def test_job_events_name_the_folder_the_job_saves_to(tmp_path):
    """The status bar's OUT follows a download sent elsewhere (the Feed's SAVE TO, a vault sync):
    every event of a job says where it saves. /api/v1/events leaves the path out."""
    from mellow import server
    events = []
    elsewhere = str(tmp_path / 'Music' / 'Lo-fi')
    with patch('mellow.downloader.download_video', side_effect=_fake_dl_failing(set())):
        _make_manager(events).run_job(_multi_job(elsewhere, ['https://youtu.be/a'], job_type='feed'))
        sync = dict(_multi_job(str(tmp_path), ['https://youtu.be/b'], job_id='sync'), sync_path=elsewhere)
        _make_manager(events).run_job(sync)
    assert events and {e['job_folder'] for e in events} == {elsewhere}
    assert all('job_folder' not in (server._v1_event(e) or {}) for e in events)


def test_a_restored_job_is_marked_resumed_and_keeps_its_first_start(tmp_path):
    from mellow import downloader
    saved = [{'id': 'j1', 'url': 'https://youtu.be/x', 'output_dir': str(tmp_path), 'type': 'feed',
              'opts': {'mode': 'audio', 'started_at': 1000.5}}]
    with patch.object(jobs, 'QUEUE_STATE_PATH', tmp_path / 'queue.json'), \
            patch('mellow.downloader.download_video', return_value='success') as dl:
        jobs.QUEUE_STATE_PATH.write_text(json.dumps(saved), encoding="utf-8")
        m = jobs.JobManager()
        m.start(lambda e: None)
        m.restore_pending()
        assert m.wait_idle(10)
    opts = dl.call_args.args[2]
    assert opts['resumed'] is True and opts['started_at'] == 1000.5
    assert downloader.own_files_since(opts) == 1000.5
    assert downloader.own_files_since({'started_at': 1000.5}) is None       # not resumed
    assert downloader.own_files_since({'resumed': True}) is None             # saved by an older version


def test_retrying_a_crashed_sync_from_its_error_reruns_the_whole_sync(client, tmp_path):
    """A sync of two playlists that crashed showed a failed item with the job's
    url (the folder, as server._enqueue_vault_sync names such a sync); its
    RETRY queued a plain "download" of that local path."""
    from mellow import jobs as jobs_mod
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    events = []
    jobs_mod.manager._push = events.append
    with patch('mellow.downloader.download_video', side_effect=RuntimeError('boom')):
        job = jobs_mod.manager.enqueue(str(tmp_path), str(tmp_path), {'mode': 'library'}, 'lib1',
                                       job_type='sync', label='Sync — Mix', multi_urls=urls,
                                       sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
    error = next(e for e in events if e.get('status') == 'error' and e.get('job_id') == job['id'])
    with patch('mellow.downloader.download_video', return_value='success') as dl:
        # What the Queue's FAILED tab sends for it: the job, no link
        r = client.post(f"/api/queue/{job['id']}/retry", json={})
        assert jobs_mod.manager.wait_idle(10)
        # An older page still sends the error's link: that's the job too
        r2 = client.post(f"/api/queue/{job['id']}/retry", json={'url': error['url']})
        assert jobs_mod.manager.wait_idle(10)
    assert error['url'] == str(tmp_path)
    assert [c[0][0] for c in dl.call_args_list[:2]] == urls
    for resp in (r, r2):
        again = next(j for j in jobs_mod.manager.status()['jobs'] if j['id'] == resp.get_json()['job_id'])
        assert (again['type'], again['sync_path'], again['label']) == ('sync', str(tmp_path), 'Sync — Mix')


def test_retrying_one_playlist_of_a_sync_keeps_it_a_sync_of_that_folder(client, tmp_path):
    """One playlist of several couldn't be read (its item_failed carries the
    playlist link): RETRY syncs that playlist into the folder, not a plain
    download of it."""
    from mellow import jobs as jobs_mod
    urls = ['https://youtube.com/playlist?list=A', 'https://youtube.com/playlist?list=B']
    with patch('mellow.downloader.download_video', return_value='success') as dl:
        job = jobs_mod.manager.enqueue(urls[0], str(tmp_path), {'mode': 'library'}, 'lib1',
                                       job_type='sync', label='Sync — Mix', multi_urls=urls,
                                       sync_path=str(tmp_path))
        assert jobs_mod.manager.wait_idle(10)
        r = client.post(f"/api/queue/{job['id']}/retry", json={'url': urls[1]})
        assert jobs_mod.manager.wait_idle(10)
    assert [c[0][0] for c in dl.call_args_list] == urls + [urls[1]]
    again = next(j for j in jobs_mod.manager.status()['jobs'] if j['id'] == r.get_json()['job_id'])
    assert (again['type'], again['sync_path'], again['label']) == ('sync', str(tmp_path), 'Sync — Mix')
    assert again.get('multi_urls') is None and again['url'] == urls[1]
