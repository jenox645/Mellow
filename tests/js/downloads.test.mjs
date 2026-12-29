// node --test tests/js — the progress-event reducer (gui/lib/downloads.js)
import { test } from 'node:test';
import assert from 'node:assert/strict';

import './words.mjs';
import { applyEvent, downloadsReducer, initialDownloads, isTold, retryBody } from '../../gui/lib/downloads.js';
import { setLanguage, t } from '../../gui/lib/i18n.js';

const MIRROR_NOT_APPLIED = t('notify.sync.mirrorNotApplied');

const run = (events, state = initialDownloads()) =>
  events.reduce((s, data) => downloadsReducer(s, { type: 'event', data, now: 1000 }), state);
const types = s => s.effects.map(fx => fx.type);

test('a single download: progress, item, saved file, done', () => {
  const s = run([
    { status: 'starting', job_id: 'j1' },
    { status: 'downloading', job_id: 'j1', pct: 40, speed: 1e6, eta: 5, current_item_title: 'Song' },
    { status: 'item_done', job_id: 'j1', video_id: 'v1', title: 'Song' },
    { status: 'item_saved', job_id: 'j1', file_path: '/m/Song.mp3', file_size: 123 },
  ]);
  assert.equal(s.appState, 'downloading');
  assert.equal(s.primaryJob, 'j1');
  assert.equal(s.dlState.pct, 40);
  assert.deepEqual(s.activeJobs.j1.title, 'Song');
  assert.equal(s.speedHistory.at(-1), 1e6);
  assert.deepEqual(s.completedItems.map(i => [i.title, i.file_path, i.file_size]), [['Song', '/m/Song.mp3', 123]]);
  const done = run([{ status: 'complete', job_id: 'j1', title: 'Song', file_path: '/m/Song.mp3' }], s);
  assert.equal(done.appState, 'idle');
  assert.equal(done.dlState, null);
  assert.equal(done.primaryJob, null);
  assert.deepEqual(done.activeJobs, {});
  assert.deepEqual(types(done), ['chime', 'notify', 'desktop', 'refreshStats', 'refreshVault']);
  assert.equal(done.effects[1].title, 'Download Complete');
  assert.equal(done.effects[1].file, '/m/Song.mp3');
});

test('a playlist: items leave the pending list once, and the end is celebrated', () => {
  let s = downloadsReducer(initialDownloads(), { type: 'playlist_started', name: 'Mix', count: 3 });
  s = downloadsReducer(s, { type: 'set', key: 'playlistItems',
    value: [{ idx: 1, title: 'A' }, { idx: 2, title: 'B' }, { idx: 3, title: 'C' }] });
  s = run([
    { status: 'starting', job_id: 'p' },
    { status: 'item_done', job_id: 'p', video_id: 'b', playlist_index: 2, title: 'B' },
    { status: 'item_done', job_id: 'p', video_id: 'b', playlist_index: 2, title: 'B' },   // repeated
  ], s);
  assert.deepEqual(s.playlistItems.map(i => i.title), ['A', 'C']);
  assert.equal(s.playlistCompletedCount, 1);
  assert.equal(s.completedItems.length, 1);
  s = run([{ status: 'complete', job_id: 'p' }], s);
  assert.equal(s.playlistItems, null);
  assert.equal(s.playlistActive, false);
  assert.deepEqual(s.effects.at(-1), { type: 'victory', sync: false, name: 'Mix', count: 3 });
});

test('an item that matches nothing leaves the pending list alone', () => {
  const s = applyEvent({ ...initialDownloads(), playlistItems: [{ idx: 1, title: 'A' }] },
    { status: 'item_done', title: 'Unknown' });
  assert.deepEqual(s.playlistItems, [{ idx: 1, title: 'A' }]);
});

test('a background job finishing leaves the main panel to its own job', () => {
  const s = run([
    { status: 'starting', job_id: 'main' },
    { status: 'downloading', job_id: 'main', pct: 10 },
    { status: 'downloading', job_id: 'bg', pct: 90 },
    { status: 'complete', job_id: 'bg', title: 'Other' },
  ]);
  assert.equal(s.primaryJob, 'main');
  assert.equal(s.dlState.pct, 10);
  assert.equal(s.appState, 'downloading');
  assert.deepEqual(Object.keys(s.activeJobs), ['main']);
  assert.ok(types(s).includes('notify'));
});

test('errors: explained ones carry their fix, unexplained extraction errors offer an update', () => {
  const explained = run([{ status: 'starting', job_id: 'e' },
    { status: 'error', job_id: 'e', message: 'raw', title: 'Sign-in needed', hint: 'Use cookies', action: 'open_config' }]);
  assert.equal(explained.appState, 'error');
  assert.deepEqual(explained.effects[0],
    { type: 'notify', title: 'Sign-in needed', body: 'Use cookies', kind: 'error', action: 'open_config' });
  assert.equal(explained.failedItems[0].hint, 'Sign-in needed — Use cookies');
  const breakage = run([{ status: 'error', message: 'Unable to extract player response' }]);
  assert.equal(breakage.effects[0].action, 'update_ytdlp');
  const ffmpeg = run([{ status: 'error', message: 'Unable to extract x', code: 'ffmpeg_missing' }]);
  assert.equal(ffmpeg.effects[0].action, 'get_ffmpeg');
  assert.equal(ffmpeg.failedCount, 1);
});

test('a paused download has no speed and no time left', () => {
  const going = { status: 'downloading', job_id: 'c', pct: 5, speed: 900, eta: 4 };
  let s = run([{ status: 'starting', job_id: 'c' }, going, { ...going, job_id: 'd' }, { status: 'paused' }]);
  const still = () => {
    assert.deepEqual([s.dlState.speed, s.dlState.eta, s.dlState.pct], [0, null, 5]);
    assert.deepEqual(Object.values(s.activeJobs).map(j => [j.speed, j.eta]), [[0, null], [0, null]]);
    assert.equal(s.speedHistory.at(-1), 0);
  };
  still();
  s = run([going], s);   // sent just before PAUSE took hold
  still();
  s = run([{ status: 'resumed' }, going], s);
  assert.equal(s.dlState.speed, 900);
});

test('a job that ends while paused leaves no paused count behind', () => {
  for (const status of ['cancelled', 'error', 'complete']) {
    const s = run([{ status: 'starting', job_id: 'c' }, { status: 'paused' }, { status, job_id: 'c', message: 'x' }]);
    assert.deepEqual([s.isPaused, s.pausedCount], [false, 0], status);
  }
});

// What the server keeps (mellow/outcomes.py) and what the page heard are the same events
const told = (e, at) => ({ job_id: 'j', job_type: 'sync', job_label: 'Sync — Mix', ...e, at });
const recap = (events, state = initialDownloads()) => downloadsReducer(state, { type: 'recap', events });
const lists = s => [s.completedItems.map(i => [i.title, i.file_path]), s.failedItems.map(i => [i.title, i.jobId, i.url, i.wholeJob]), s.failedCount];
const PAST = [
  told({ status: 'sync_plan', total: 4, have: 1, new: 3, items: ['a', 'b', 'c'].map((id, i) => ({ idx: i + 1, id, video_id: id, title: id })) }, 1),
  told({ status: 'item_done', video_id: 'a', title: 'a' }, 2),
  told({ status: 'item_saved', file_path: '/m/a.mp3', file_size: 5 }, 3),
  told({ status: 'item_failed', message: 'gone', url: 'u' }, 4),
  { status: 'error', job_id: 'k', message: 'no', url: 'k', at: 5 }];

test('a page opened later has the lists of one that was there, and announces nothing', () => {
  const there = run(PAST), later = recap(PAST);
  assert.deepEqual(lists(later), lists(there));
  assert.deepEqual(later.completedItems, there.completedItems);
  assert.deepEqual(later.effects, []);
  assert.equal(later.failedCount, 2);
  assert.deepEqual([later.playlistItems.map(i => i.title), later.playlistCompletedCount, later.playlistTotalCount, later.syncPlan.name, later.playlistJobId],
    [['b', 'c'], 1, 3, 'Mix', 'j']);
  assert.deepEqual([later.dlState, later.appState, later.primaryJob], [null, 'idle', null]);
});

test('a page that was there keeps what it has, once', () => {
  const there = run(PAST);
  const again = recap(PAST, there);
  assert.deepEqual(lists(again), lists(there));
  assert.deepEqual(again.playlistItems, there.playlistItems);
  // heard after the server answered
  const newer = recap(PAST, run([told({ status: 'item_done', video_id: 'b', title: 'b' }, 6), told({ status: 'item_failed', message: 'x' }, 7)]));
  assert.deepEqual(newer.completedItems.map(i => i.title), ['b', 'a']);
  assert.equal(newer.failedCount, 3);
  assert.deepEqual([newer.playlistItems.map(i => i.title), newer.playlistCompletedCount], [['c'], 2]);
  // a sync that ended since leaves no list behind
  assert.equal(recap(PAST, run([told({ status: 'complete' }, 8)])).syncPlan, null);
});

test('a failure told twice counts once', () => {
  const s = run([{ status: 'error', job_id: 'k', message: 'no', at: 9 }], recap(PAST));
  assert.equal(s.failedCount, 2);
});

// What a Feed playlist still has to download, as /api/queue/outcomes tells it: without what is over
const PLAYLIST = [
  told({ status: 'item_done', video_id: 'a', title: 'a', playlist_index: 1 }, 1),
  told({ status: 'item_failed', message: 'gone', url: 'b' }, 2),
  told({ status: 'playlist_plan', total: 5, done: 1, items: ['c', 'd'].map((id, i) => ({ idx: i + 3, id, url: 'x/' + id, title: id })) }, 3)];
const pendingOf = s => [s.playlistItems && s.playlistItems.map(i => i.title), s.playlistCompletedCount, s.playlistTotalCount, s.playlistJobId];

test('a page opened during a playlist lists what is still to come, once', () => {
  const s = recap(PLAYLIST);
  assert.deepEqual(pendingOf(s), [['c', 'd'], 1, 5, 'j']);
  assert.deepEqual([s.completedItems.map(i => i.title), s.failedCount, s.syncPlan, s.effects], [['a'], 1, null, []]);
  assert.equal(isTold(s), true);
  // it goes on: heard live, or after the server answered
  const next = told({ status: 'item_done', video_id: 'c', title: 'c', playlist_index: 3 }, 4);
  assert.deepEqual(pendingOf(run([next], s)), [['d'], 2, 5, 'j']);
  assert.deepEqual(pendingOf(recap(PLAYLIST, run([next]))), [['d'], 2, 5, 'j']);
  assert.deepEqual(pendingOf(recap([...PLAYLIST, next])), [['d'], 2, 5, 'j']);    // finished while it answered
});

test('the list goes with its job, whatever its end and whichever is on the main panel', () => {
  for (const status of ['complete', 'error', 'cancelled']) {
    for (const before of [[], [{ status: 'starting', job_id: 'other' }]]) {
      const s = run([...before, told({ status, message: 'x' }, 9)], recap(PLAYLIST));
      assert.deepEqual([s.playlistItems, s.playlistJobId, isTold(s)], [null, null, false], status);
    }
  }
  assert.equal(recap(PLAYLIST, run([told({ status: 'complete' }, 9)])).playlistItems, null);     // ended since
});

test('a playlist resumed while the page is open brings its list', () => {
  const s = run([PLAYLIST[2]]);
  assert.deepEqual(pendingOf(s), [['c', 'd'], 1, 5, 'j']);
  // yt-dlp finds the earlier files there and says "done" again: they were counted
  assert.deepEqual(pendingOf(run([PLAYLIST[0]], s)), [['c', 'd'], 1, 5, 'j']);
});

test("a playlist's list replaces no other, and a sync's doesn't replace it", () => {
  const mine = value => downloadsReducer(initialDownloads(), { type: 'set', key: 'playlistItems', value });
  const picked = mine([{ idx: 1, title: 'being picked', selected: false }]);
  assert.equal(run([PLAYLIST[2]], picked), picked);
  assert.deepEqual(recap(PLAYLIST, picked).playlistItems, picked.playlistItems);
  const started = downloadsReducer(initialDownloads(), { type: 'playlist_started', name: 'Mix', count: 5 });
  assert.equal(run([PLAYLIST[2]], started), started);
  const sync = { status: 'sync_plan', job_id: 's', job_label: 'Sync — S (1 playlist(s))', total: 1, new: 1, items: [{ idx: 1, title: 's' }] };
  assert.deepEqual(run([sync], recap(PLAYLIST)).playlistItems.map(i => i.title), ['c', 'd']);
  assert.deepEqual(run([PLAYLIST[2]], run([sync])).playlistItems.map(i => i.title), ['s']);
});

test('a list analyzed in the Feed is its own again', () => {
  const s = downloadsReducer(recap(PLAYLIST), { type: 'set', key: 'playlistJobId', value: null });
  assert.equal(isTold(s), false);
  assert.deepEqual(run([told({ status: 'cancelled' }, 9)], s).playlistItems.map(i => i.title), ['c', 'd']);   // not wiped by j's end
  // The link box edited: the list is let go of while its job goes on
  const without = downloadsReducer(recap(PLAYLIST), { type: 'set', key: 'playlistItems', value: null });
  assert.deepEqual(pendingOf(run([told({ status: 'item_done', video_id: 'c', title: 'c' }, 4)], without)).slice(0, 2), [null, 2]);
});

test('what is retried leaves the failed list', () => {
  const s = run([...PAST, told({ status: 'item_failed', message: 'gone', url: 'v' }, 6)]);
  const one = run([{ status: 'retried', job_id: 'j', url: 'u' }], s);
  assert.deepEqual([one.failedItems.map(i => i.url), one.failedCount], [['v', 'k'], 2]);
  const whole = run([{ status: 'retried', job_id: 'j', url: null }], s);
  assert.deepEqual([whole.failedItems.map(i => i.url), whole.failedCount], [['k'], 1]);
});

test('a download beside a sync is not one of its items', () => {
  const s = run([PAST[0], { status: 'item_done', job_id: 'other', title: 'b', at: 2 }]);
  assert.deepEqual([s.playlistItems.length, s.playlistCompletedCount, s.completedItems.length], [3, 0, 1]);
});

test('pause, resume and cancel', () => {
  let s = run([{ status: 'starting', job_id: 'c' }, { status: 'downloading', job_id: 'c', pct: 5 }, { status: 'paused' }]);
  assert.equal(s.isPaused, true);
  assert.equal(s.dlState.paused, true);
  s = run([{ status: 'resumed' }], s);
  assert.equal(s.isPaused, false);
  s = run([{ status: 'cancelled', job_id: 'c' }], s);
  assert.equal(s.appState, 'idle');
  assert.equal(s.dlState, null);
  assert.equal(s.effects.at(-1).title, 'Cancelled');
});

test('effects are handed over once, newer ones kept', () => {
  let s = run([{ status: 'warning', message: 'a' }, { status: 'warning', message: 'b' }]);
  assert.equal(s.effects.length, 2);
  s = downloadsReducer(s, { type: 'effects_done', count: 1 });
  assert.deepEqual(s.effects.map(fx => fx.body), ['b']);
  assert.equal(downloadsReducer(s, { type: 'effects_done', count: 0 }), s);
});

test('set works like setState, and unknown events change nothing', () => {
  let s = downloadsReducer(initialDownloads(), { type: 'set', key: 'failedCount', value: 2 });
  s = downloadsReducer(s, { type: 'set', key: 'failedCount', value: n => n + 1 });
  assert.equal(s.failedCount, 3);
  assert.equal(applyEvent(s, { status: 'something_new' }), s);
  assert.equal(applyEvent(s, { status: 'item_saved', job_id: 'none' }), s);
});

test('queue finished and yt-dlp update toasts', () => {
  assert.deepEqual(types(run([{ status: 'queue_done', count: 1 }])), ['desktop']);
  assert.equal(run([{ status: 'queue_done', count: 3 }]).effects[0].title, 'Queue Finished');
  assert.equal(run([{ status: 'ytdlp_updated', ok: true, restart_required: true }]).effects[0].title, 'Restart To Finish');
  assert.equal(run([{ status: 'ytdlp_updated', ok: false, message: 'x' }]).effects[0].kind, 'error');
  assert.equal(run([{ status: 'ytdlp_updated', ok: false, message: 'x' }]).effects[0].body, 'x');
});

test('MellowDLP updating itself: progress, then the restart or a failure', () => {
  let s = run([{ status: 'app_update', stage: 'downloading', pct: 0, version: '2.1.0' },
    { status: 'app_update', stage: 'downloading', pct: 42, version: '2.1.0' }]);
  assert.deepEqual(s.appUpdate, { stage: 'downloading', pct: 42, version: '2.1.0' });
  assert.equal(s.effects.length, 0);
  s = run([{ status: 'app_update', stage: 'downloading', pct: 42, version: '2.1.0', waiting: true }], s);
  assert.equal(s.appUpdate.waiting, true);        // no connection for now
  s = run([{ status: 'app_update', stage: 'restarting', version: '2.1.0' }], s);
  assert.equal(s.appUpdate.waiting, undefined);
  assert.equal(s.appUpdate.stage, 'restarting');
  s = run([{ status: 'app_update', stage: 'error', message: "doesn't match its published checksum" }], s);
  assert.equal(s.appUpdate, null);
  assert.deepEqual(s.effects.at(-1), { type: 'notify', title: 'Update Failed',
    body: "doesn't match its published checksum", kind: 'error', action: 'open_release' });
});

test('GET FFMPEG: progress, then done (refresh) or a failure with retry; warnings offer it', () => {
  let s = run([{ status: 'ffmpeg_install', stage: 'downloading', pct: 0, version: '9.0' },
    { status: 'ffmpeg_install', stage: 'downloading', pct: 63, version: '9.0' }]);
  assert.deepEqual(s.ffmpegInstall, { stage: 'downloading', pct: 63, version: '9.0' });
  // The connection is away for a moment, then back; CANCEL puts the button back without a word
  s = run([{ status: 'ffmpeg_install', stage: 'downloading', pct: 63, version: '9.0', waiting: true }], s);
  assert.equal(s.ffmpegInstall.waiting, true);
  const cancelled = run([{ status: 'ffmpeg_install', stage: 'cancelled' }], s);
  assert.deepEqual([cancelled.ffmpegInstall, types(cancelled)], [null, []]);
  s = run([{ status: 'ffmpeg_install', stage: 'downloading', pct: 64, version: '9.0' }], s);
  assert.equal(s.ffmpegInstall.waiting, undefined);
  s = run([{ status: 'ffmpeg_install', stage: 'installing', version: '9.0' }], s);
  assert.equal(s.ffmpegInstall.stage, 'installing');
  const done = run([{ status: 'ffmpeg_install', stage: 'done', version: '9.0', detail: 'ffmpeg version n9.0.2' }], s);
  assert.equal(done.ffmpegInstall, null);
  assert.deepEqual(types(done), ['notify', 'refreshStats']);
  assert.equal(done.effects[0].body, 'ffmpeg version n9.0.2');
  const failed = run([{ status: 'ffmpeg_install', stage: 'error', message: 'checksum' }], s);
  assert.equal(failed.ffmpegInstall, null);
  assert.equal(failed.effects[0].action, 'get_ffmpeg');
  assert.equal(run([{ status: 'warning', code: 'ffmpeg_missing', message: 'm' }]).effects[0].action, 'get_ffmpeg');
  assert.equal(run([{ status: 'warning', code: 'sponsorblock_skipped', message: 'm' }]).effects[0].action, null);
});

test('a vault sync that brought new songs is celebrated, an up-to-date one is not', () => {
  const sync = (id, items) => [
    { status: 'starting', job_id: id, job_type: 'sync', job_label: 'Sync — Lofi Beats (1 playlist(s))' },
    ...items.map(v => ({ status: 'item_done', job_id: id, job_type: 'sync', video_id: v, title: v })),
    { status: 'complete', job_id: id, job_type: 'sync', job_label: 'Sync — Lofi Beats (1 playlist(s))' },
  ];
  // Started from the Vault or by auto-sync: the Feed never said a playlist started
  let s = run(sync('s1', ['a', 'b', 'c']));
  assert.deepEqual(s.effects.at(-1), { type: 'victory', sync: true, name: 'Lofi Beats', count: 3 });
  s = run(sync('s2', []));
  assert.ok(!types(s).includes('victory'));
  // A library sync's label, and a sync finishing behind another download
  s = run([
    { status: 'starting', job_id: 'main' },
    { status: 'starting', job_id: 'lib', job_type: 'sync', job_label: 'Library sync — Chill Mix' },
    { status: 'item_done', job_id: 'lib', job_type: 'sync', video_id: 'x' },
    { status: 'complete', job_id: 'lib', job_type: 'sync', job_label: 'Library sync — Chill Mix' },
  ]);
  assert.deepEqual(s.effects.at(-1), { type: 'victory', sync: true, name: 'Chill Mix', count: 1 });
  assert.deepEqual(s.jobItemsDone, {});
});

test('a sync lists what it will download and what the folder has, then says how it went', () => {
  const label = 'Sync — Lofi Beats (1 playlist(s))';
  const ev = (status, extra = {}) => ({ status, job_id: 's', job_type: 'sync', job_label: label, ...extra });
  let s = run([
    ev('sync_plan', { total: 4, have: 2, new: 2, failed_playlists: [],
      items: [{ idx: 2, id: 'b', title: 'B' }, { idx: 4, id: 'd', title: 'D' }],
      have_items: [{ idx: 1, id: 'a', title: 'A' }, { idx: 3, id: 'c', title: 'C' }] }),
    ev('starting'),
  ]);
  // Only what will be downloaded is pending; the rest is listed as in the folder
  assert.deepEqual(s.playlistItems.map(i => i.title), ['B', 'D']);
  assert.deepEqual({ ...s.syncPlan, haveItems: s.syncPlan.haveItems.map(i => i.title) },
    { jobId: 's', name: 'Lofi Beats', total: 4, have: 2, new: 2, haveItems: ['A', 'C'], failed: 0 });
  s = run([ev('item_done', { video_id: 'b', title: 'B' })], s);
  assert.deepEqual(s.playlistItems.map(i => i.title), ['D']);
  s = run([ev('item_done', { video_id: 'd', title: 'D' }),
    ev('complete', { sync_summary: { new: 2, already: 2, failed: 0 } })], s);
  assert.equal(s.syncPlan, null);
  assert.equal(s.playlistItems, null);
  const toast = s.effects.find(fx => fx.type === 'notify');
  assert.deepEqual([toast.title, toast.body], ['Sync Complete', 'Lofi Beats: 2 new · 2 already in the folder']);
  assert.deepEqual(s.effects.at(-1), { type: 'victory', sync: true, name: 'Lofi Beats', count: 2 });

  // Up to date (a periodic sync, say): a quiet toast, no sound, no desktop notification, no celebration
  s = run([ev('sync_plan', { total: 3, have: 3, new: 0, items: [], have_items: [] }),
    ev('complete', { sync_summary: { new: 0, already: 3, failed: 0 } })]);
  assert.deepEqual(types(s), ['notify', 'refreshStats', 'refreshVault']);
  assert.equal(s.effects[0].title, 'Sync: Up To Date');
  assert.equal(s.effects[0].body, 'Lofi Beats: up to date, nothing new (3 already in the folder)');
});

test("a sync plan doesn't take the list from a Feed playlist or another job's panel", () => {
  const plan = { status: 'sync_plan', job_id: 's', job_type: 'sync', total: 1, have: 0, new: 1,
    items: [{ idx: 1, id: 'x', title: 'X' }], have_items: [] };
  let s = downloadsReducer(initialDownloads(), { type: 'playlist_started', name: 'Mix', count: 2 });
  s = run([plan], s);
  assert.equal(s.syncPlan, null);
  s = run([{ status: 'starting', job_id: 'feed' }, plan]);
  assert.equal(s.syncPlan, null);
  // A failed or cancelled sync takes its plan along
  s = run([plan, { status: 'cancelled', job_id: 's', job_type: 'sync' }]);
  assert.equal(s.syncPlan, null);
  assert.equal(s.playlistItems, null);
});

test('the pending list belongs to a job until that job ends', () => {
  let s = downloadsReducer(initialDownloads(), { type: 'set', key: 'playlistJobId', value: 'p' });
  s = run([{ status: 'starting', job_id: 'other' }, { status: 'complete', job_id: 'other' }], s);
  assert.equal(s.playlistJobId, 'p');            // another job ending leaves it alone
  s = run([{ status: 'cancelled', job_id: 'p' }], s);
  assert.equal(s.playlistJobId, null);
  // A sync's plan: ✕ skips in the sync
  s = run([{ status: 'sync_plan', job_id: 's', job_type: 'sync', total: 1, have: 0, new: 1,
    items: [{ idx: 1, id: 'x' }], have_items: [] }]);
  assert.equal(s.playlistJobId, 's');
  s = run([{ status: 'complete', job_id: 's', job_type: 'sync' }], s);
  assert.equal(s.playlistJobId, null);
});

// ── resync: the job list re-read after the progress stream dropped ──────────
const resync = (jobs, state) => downloadsReducer(state, { type: 'resync', jobs, now: 2000 });
const twice = (jobs, state) => resync(jobs, resync(jobs, state));
const running = () => run([
  { status: 'starting', job_id: 'j1' },
  { status: 'downloading', job_id: 'j1', pct: 40, current_item_title: 'Song', job_label: 'Song', job_type: 'download' },
]);

test('resync: a job that finished unseen ends once two lists say so', () => {
  const list = [{ id: 'j1', status: 'complete', label: 'https://x/song', type: 'download' }];
  const once = resync(list, running());
  assert.equal(once.appState, 'downloading');      // its own event may still be coming
  assert.deepEqual(once.resyncPending, ['j1']);
  const s = resync(list, once);
  assert.equal(s.appState, 'idle');
  assert.equal(s.primaryJob, null);
  assert.deepEqual(s.activeJobs, {});
  assert.deepEqual(s.resyncPending, []);
  const toast = s.effects.find(fx => fx.type === 'notify');
  assert.equal(toast.title, 'Download Complete');
  assert.equal(toast.body, 'Song');
  // The real event arriving late changes nothing and says nothing twice
  assert.equal(run([{ status: 'complete', job_id: 'j1', title: 'Song' }], s), s);
});

test('resync: the real event arriving between two lists wins, with its details', () => {
  const list = [{ id: 'j1', status: 'complete', label: 'Song' }];
  const once = resync(list, running());
  const real = run([{ status: 'complete', job_id: 'j1', title: 'Song', warning: '1 of 2 links failed' }], once);
  assert.equal(real.effects.find(fx => fx.type === 'notify').title, 'Downloaded With Limits');
  const after = resync(list, real);
  assert.equal(after.effects.length, real.effects.length);   // nothing repeated
});

test('resync: a failed job shows its error, a cancelled one ends quietly', () => {
  const failed = twice([{ id: 'j1', status: 'failed', label: 'Song', error: 'HTTP Error 403' }], running());
  assert.equal(failed.appState, 'error');
  assert.equal(failed.failedItems[0].title, 'HTTP Error 403');
  assert.equal(failed.failedItems[0].hint, null);
  assert.match(failed.effects.find(fx => fx.type === 'notify').body, /HTTP Error 403/);
  const cancelled = twice([{ id: 'j1', status: 'cancelled', label: 'Song' }], running());
  assert.equal(cancelled.appState, 'idle');
  assert.ok(!types(cancelled).includes('notify'));
});

test('resync: progress buffered behind the resync does not revive the job', () => {
  const s = twice([{ id: 'j1', status: 'complete', label: 'Song' }], running());
  const late = run([{ status: 'downloading', job_id: 'j1', pct: 90 }, { status: 'processing', job_id: 'j1' }], s);
  assert.equal(late, s);
});

test('resync: a job still running or queued is left alone', () => {
  const s = running();
  assert.equal(resync([{ id: 'j1', status: 'active' }], s), s);
  assert.equal(resync([{ id: 'j1', status: 'queued' }], s), s);
});

test('resync: a job missing from the list ends only when the next list misses it too', () => {
  const once = resync([], running());
  assert.equal(once.appState, 'downloading');
  assert.deepEqual(once.resyncPending, ['j1']);
  const back = resync([{ id: 'j1', status: 'active' }], once);
  assert.deepEqual(back.resyncPending, []);
  assert.equal(back.appState, 'downloading');
  const gone = resync([], once);
  assert.equal(gone.appState, 'idle');
  assert.deepEqual(gone.resyncPending, []);
});

test('resync: a background job that ended leaves the main panel to the primary one', () => {
  const s = run([{ status: 'downloading', job_id: 'j2', pct: 10, job_label: 'Other' }], running());
  const after = twice([{ id: 'j1', status: 'active' }, { id: 'j2', status: 'complete', label: 'Other' }], s);
  assert.equal(after.appState, 'downloading');
  assert.equal(after.primaryJob, 'j1');
  assert.deepEqual(Object.keys(after.activeJobs), ['j1']);
});

test('a duplicate terminal event for the same job is ignored', () => {
  const done = run([{ status: 'complete', job_id: 'j1', title: 'Song' }], running());
  assert.equal(run([{ status: 'error', job_id: 'j1', message: 'x' }], done), done);
});

test("a MIRROR folder synced without its preview says, once, that it only added", () => {
  const label = 'Sync — Lofi Beats (1 playlist(s))';
  const ev = (status, extra = {}) => ({ status, job_id: 's', job_type: 'sync', job_label: label, ...extra });
  let s = run([ev('starting'), ev('item_done', { video_id: 'b', title: 'B' }),
    ev('complete', { sync_summary: { new: 1, already: 2, failed: 0, mirror_not_applied: true } })]);
  const toasts = s.effects.filter(fx => fx.type === 'notify');
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0].body, 'Lofi Beats: 1 new · 2 already in the folder · ' + MIRROR_NOT_APPLIED);
  assert.match(MIRROR_NOT_APPLIED, /SYNC OPTIONS/);
  // Nothing new (auto-sync): the quiet toast still says it
  s = run([ev('complete', { sync_summary: { new: 0, already: 3, failed: 0, mirror_not_applied: true } })]);
  assert.equal(s.effects[0].body, 'Lofi Beats: up to date, nothing new (3 already in the folder) · ' + MIRROR_NOT_APPLIED);
  // An add-only folder: no note
  s = run([ev('complete', { sync_summary: { new: 0, already: 3, failed: 0 } })]);
  assert.ok(!s.effects[0].body.includes('SYNC OPTIONS'));
});

test('RETRY: a failed job is retried whole, a failed item by its link', () => {
  // A sync of two playlists that crashed: its error names only the first link
  const s = run([
    { status: 'item_failed', job_id: 'j1', url: 'https://youtu.be/item', message: 'Private video' },
    { status: 'error', job_id: 'j1', job_type: 'sync', url: 'https://youtube.com/playlist?list=A', message: 'boom' },
  ]);
  const [job, item] = s.failedItems;
  assert.equal(job.jobId, 'j1');
  assert.deepEqual(retryBody(job), {});
  assert.deepEqual(retryBody(item), { url: 'https://youtu.be/item' });
});

test('a failed item is named: its message rarely says which one it is', () => {
  const raw = 'ERROR: unable to download video data: HTTP Error 403: Forbidden';
  const s = run([
    { status: 'item_failed', job_id: 'j1', item: 'Song A', url: 'https://site/a', message: raw, title: 'Refused', hint: 'Try later' },
    { status: 'item_failed', job_id: 'j1', item: 'Song B', message: 'odd' },
    { status: 'item_failed', job_id: 'j1', message: 'odd' },
  ]);
  assert.deepEqual(s.failedItems.map(i => [i.hint, i.title, i.url]), [
    [null, 'odd', null], [null, 'Song B: odd', null], ['Song A: Refused — Try later', raw, 'https://site/a']]);
});

test('a download that has only started already names its job: CANCEL stops that one, not every download', () => {
  // A clip ffmpeg is cutting sends no progress for a while; the panel's state
  // had no job id then, and CANCEL fell back to /api/cancel (all jobs)
  const s = run([
    { status: 'starting', job_id: 'other' },
    { status: 'downloading', job_id: 'other', pct: 10 },
    { status: 'complete', job_id: 'other', title: 'Done' },
    { status: 'starting', job_id: 'clip' },
  ]);
  assert.equal(s.primaryJob, 'clip');
  assert.equal(s.dlState.job_id, 'clip');
  const single = run([{ status: 'starting' }]);
  assert.equal(single.dlState.job_id, undefined);
});

test('a mellowdlp:// link asks the Feed to analyze it and changes nothing else', () => {
  const before = initialDownloads();
  const after = applyEvent(before, { status: 'open_link', url: 'https://example.com/watch?v=1' });
  assert.deepEqual(after.effects, [{ type: 'open_link', url: 'https://example.com/watch?v=1' }]);
  assert.equal(after.dlState, before.dlState);
  assert.equal(after.appState, before.appState);
});

test('a batch of messages is the same as applying them one by one, effects in order', () => {
  const events = [
    { status: 'starting', job_id: 's', job_type: 'sync', job_label: 'Sync — Mix (1 playlist(s))' },
    { status: 'sync_plan', job_id: 's', job_label: 'Sync — Mix (1 playlist(s))', total: 2, new: 2, have: 0,
      items: [{ idx: 1, title: 'A', video_id: 'a' }, { idx: 2, title: 'B', video_id: 'b' }] },
    { status: 'downloading', job_id: 's', pct: 50, speed: 2e6, current_item_title: 'A' },
    { status: 'item_done', job_id: 's', video_id: 'a', playlist_index: 1, title: 'A' },
    { status: 'processing', job_id: 's' },
    { status: 'item_saved', job_id: 's', file_path: '/m/A.mp4', file_size: 10 },
    { status: 'item_done', job_id: 's', video_id: 'b', playlist_index: 2, title: 'B' },
    { status: 'complete', job_id: 's', job_type: 'sync', job_label: 'Sync — Mix (1 playlist(s))',
      sync_summary: { new: 2, already: 0, failed: 0 } },
    { status: 'downloading', job_id: 's', pct: 99 },   // late progress of the ended job: ignored either way
  ];
  const oneByOne = run(events);
  const batched = downloadsReducer(initialDownloads(), { type: 'events', list: events, now: 1000 });
  assert.deepEqual(batched, oneByOne);
  assert.deepEqual(types(batched), ['notify', 'chime', 'desktop', 'refreshStats', 'refreshVault', 'victory']);
  assert.equal(batched.appState, 'idle');
  assert.deepEqual(batched.completedItems.map(i => [i.title, i.file_path || null]), [['B', null], ['A', '/m/A.mp4']]);
  // Batches split anywhere give the same state
  const split = downloadsReducer(downloadsReducer(initialDownloads(), { type: 'events', list: events.slice(0, 4), now: 1000 }),
    { type: 'events', list: events.slice(4), now: 1000 });
  assert.deepEqual(split, oneByOne);
  // An empty batch changes nothing
  assert.equal(downloadsReducer(oneByOne, { type: 'events', list: [], now: 1000 }), oneByOne);
});

test("the toasts, the desktop notifications and a failure's name follow the language (#129)", () => {
  const texts = s => s.effects.filter(fx => fx.title).map(fx => [fx.type, fx.title, fx.body]);
  setLanguage('fr');
  try {
    assert.deepEqual(texts(run([{ status: 'complete', job_id: 'j1' }])),
      [['notify', 'Téléchargement terminé', 'Fichier bien enregistré'], ['desktop', 'Téléchargement terminé', '']]);
    const summary = { new: 1, already: 2, failed: 1 };
    assert.equal(texts(run([{ status: 'complete', job_id: 's', job_type: 'sync', job_label: 'Library sync — Lofi',
      sync_summary: summary }]))[0][2], 'Lofi : 1 nouveau · 2 déjà dans le dossier · 1 échec');
    const failed = run([{ status: 'error', job_id: 'e' }, { status: 'item_failed', job_id: 'e2' }]);
    assert.deepEqual(failed.failedItems.map(i => i.title), ['Élément inconnu', 'Téléchargement échoué']);
  } finally { setLanguage('en'); }
});
