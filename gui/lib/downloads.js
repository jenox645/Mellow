// Download state driven by the server's progress events (/api/progress).
//
// A pure reducer, so it runs (and is tested) without a browser. Anything
// that isn't state — toasts, the chime, refreshing stats, the victory
// overlay — is queued in `effects` for the App to carry out
// (effectsFromQueue), in the order the events arrived.
'use strict';

import { t } from './i18n.js';
import { serverText } from './server-text.js';
import { BREAKAGE_RE, COMPLETED_ITEMS_KEEP, ENDED_JOBS_KEEP, FAILED_ITEMS_KEEP, SPEED_HISTORY_LEN } from './constants.js';

export function initialDownloads() {
  return {
    appState: 'idle',          // idle | downloading | processing | error
    dlState: null,             // the latest progress of the job on the main panel
    primaryJob: null,          // that job's id ('_single' for events without one)
    activeJobs: {},            // every running job: {pct, speed, eta, title, thumb, label, type}
    seenVideoIds: [],          // item_done already counted for the primary job
    isPaused: false,
    pausedCount: 0,
    speedHistory: Array(SPEED_HISTORY_LEN).fill(0),
    playlistItems: null,       // pending items of the playlist being downloaded
    completedItems: [],        // finished items, newest first
    failedItems: [],
    failedCount: 0,
    playlistTotalCount: 0,
    playlistCompletedCount: 0,
    playlistActive: false,     // a playlist download/sync is running: celebrate its end
    jobItemsDone: {},          // items each running job finished (a sync's celebration)
    currentPlaylist: { name: '', count: 0 },
    syncJobLabel: null,
    playlistJobId: null,       // the job the pending list belongs to (✕ skips its items)
    toldJobId: null,           // the job whose list the server told this page (see isTold)
    syncPlan: null,            // the running sync's plan: {jobId, name, total, have, new, haveItems, failed}
    appUpdate: null,           // MellowDLP updating itself: {stage, pct, version}
    ffmpegInstall: null,       // GET FFMPEG running: {stage, pct, version, waiting}
    resyncPending: [],         // shown as running, but ended or missing in the last job list
    endedJobs: [],             // jobs whose terminal event was applied (a late duplicate is ignored)
    effects: [],               // side effects waiting for the App (see applyEvent)
  };
}

export function downloadsReducer(state, action) {
  switch (action.type) {
    case 'event':
      return applyEvent(state, action.data, action.now);
    case 'events':
      // The messages that came since the last batch, in order: one render for
      // all of them (a sync sends five per item, ninety a second)
      return action.list.reduce((s, data) => applyEvent(s, data, action.now), state);
    case 'resync':
      return resync(state, action.jobs || [], action.now);
    case 'recap':
      return recap(state, action.events || []);
    case 'set': {
      // setState-style: a value or an updater function, for one field
      const value = typeof action.value === 'function' ? action.value(state[action.key]) : action.value;
      return value === state[action.key] ? state : { ...state, [action.key]: value };
    }
    case 'playlist_started':
      return {
        ...state,
        playlistActive: true,
        currentPlaylist: { name: action.name || '', count: action.count || 0 },
        playlistTotalCount: action.count || 0,
        playlistCompletedCount: 0,
        failedCount: 0,
        failedItems: [],
      };
    case 'effects_done':
      // Only the ones the App has run: more may have queued meanwhile
      return action.count ? { ...state, effects: state.effects.slice(action.count) } : state;
    default:
      return state;
  }
}

// The folder a sync job's label names: "Sync — Lofi Beats (1 playlist(s))",
// "Library sync — Chill Mix"
export function syncName(label) {
  return (label || '').replace(/^(Library sync|Sync) — /, '').replace(/ \(\d+ playlist\(s\)\)$/, '');
}

// The pending list is one the server told (a sync's, a playlist's this window didn't start or no
// longer knew), not the one analyzed in the Feed: DOWNLOAD there doesn't take its items
export const isTold = s => !!s.playlistJobId && s.playlistJobId === s.toldJobId;

// The job whose list the server told ended: its lists go with it
const withoutPlan = (s, jobId) => {
  if (isTold(s) && s.toldJobId === jobId) s = { ...s, toldJobId: null, playlistItems: null };
  if (s.syncPlan && s.syncPlan.jobId === jobId) s = { ...s, syncPlan: null, playlistItems: null, syncJobLabel: null };
  return s.playlistJobId && s.playlistJobId === jobId ? { ...s, playlistJobId: null } : s;
};

// "Lofi Beats: 2 new · 63 already in the folder" for a sync's end
export function syncSummaryText(name, summary) {
  const parts = summary.new > 0
    ? [t('notify.sync.new', { count: summary.new }), t('notify.sync.already', { count: summary.already })]
    : [summary.already ? t('notify.sync.upToDateWith', { count: summary.already }) : t('notify.sync.upToDate')];
  if (summary.failed > 0) parts.push(t('notify.sync.failed', { count: summary.failed }));
  // A folder saved as MIRROR, synced without its preview (SYNC NOW, auto-sync)
  if (summary.mirror_not_applied) parts.push(t('notify.sync.mirrorNotApplied'));
  const text = parts.join(' · ');
  return name ? t('notify.sync.named', { name, text }) : text;
}

const withoutJob = (jobs, jobId) => {
  if (!jobId || !(jobId in jobs)) return jobs;
  const next = { ...jobs };
  delete next[jobId];
  return next;
};

// The main panel's job ended: back to idle (while others are still paused, the server says so
// right after: _tell_paused in server.py)
const endPrimary = (s, appState) => ({
  ...s, primaryJob: null, dlState: null, appState, isPaused: false, pausedCount: 0,
});

// A failure in words: which item, then what it was. yt-dlp's message (the line below the
// explanation, or the only one) rarely says which item it is about
const named = (f, text) => [f.item, text].filter(Boolean).join(': ');
export const failedHint = f => (f.title ? named(f, f.title + ' — ' + f.hint) : '');
export const failedLine = f => (f.title ? f.message || '' : named(f, f.message));

function failure(data, jobId, now) {
  return {
    title: failedLine(data) || t('notify.failed'),
    reason: data.code || data.reason || 'error',
    hint: failedHint(data) || null,
    url: data.url || null,
    jobId,
    // A job's own `error` stands for the whole job (a sync of several
    // playlists names only one link); an item_failed for that item
    wholeJob: data.status === 'error',
    failedAt: now,
  };
}

// What RETRY on a failed item asks /api/queue/<job>/retry for: the whole job
// when the job itself failed, else that one link
export const retryBody = item => (item.wholeJob ? {} : { url: item.url });

// Pending items of the running playlist without the one that just finished:
// by video id, else playlist position, else title — never blindly the first
function withoutFinished(items, data) {
  if (!items) return items;
  const tries = [
    data.video_id && (x => x.video_id !== data.video_id),
    data.playlist_index != null && (x => x.idx !== data.playlist_index),
    data.title && (x => x.title !== data.title),
  ].filter(Boolean);
  for (const keep of tries) {
    const rest = items.filter(keep);
    if (rest.length < items.length) return rest;
  }
  return items;
}

// The server's job list (/api/queue/status), read again after the progress
// stream reconnected or while something runs: a job this page still shows as
// running that the server says has ended gets the terminal event it missed
// (an event lost while the stream was down left the page on "downloading"
// for good). Only when two lists in a row say so: the real event, with its
// details (warning, sync summary, file), may still be on its way, and a list
// read just before a job started doesn't name it yet. A job missing from the
// list (the server keeps only the last finished ones, or restarted) ends
// quietly.
const TERMINAL = new Set(['complete', 'error', 'cancelled']);
// What a paused download does
const STANDING = { speed: 0, eta: null };
const PROGRESS = new Set(['starting', 'downloading', 'processing', 'sync_plan', 'playlist_plan']);
const PLANS = new Set(['sync_plan', 'playlist_plan']);
const TERMINAL_EVENT = { complete: 'complete', failed: 'error', cancelled: 'cancelled' };

function missedEnding(state, id, job) {
  if (!job) return { status: 'cancelled', job_id: id, quiet: true };
  const status = TERMINAL_EVENT[job.status];
  if (!status) return null;
  const base = { status, job_id: id, job_type: job.type, job_label: job.label, library_id: job.library_id,
    url: job.url, quiet: true };
  if (status === 'complete') return { ...base, title: (state.activeJobs[id] && state.activeJobs[id].title) || job.label };
  // No `title` on an error: that would read as an explained one (title + hint)
  return status === 'error' ? { ...base, message: serverText(job.error) || t('notify.failedNamed', { name: job.label || id }) } : base;
}

export function resync(state, jobs, now = Date.now()) {
  const byId = new Map(jobs.map(j => [j.id, j]));
  const running = jobs.some(j => j.status === 'active' || j.status === 'queued');
  const shown = new Set(Object.keys(state.activeJobs));
  if (state.primaryJob) shown.add(state.primaryJob);
  const pending = [];
  let s = state;
  for (const id of shown) {
    const ending = id === '_single'
      // Events without a job id: over once nothing runs at all
      ? (running ? null : { status: 'cancelled', quiet: true })
      : missedEnding(state, id, byId.get(id));
    if (!ending) continue;
    if (state.resyncPending.includes(id)) s = applyEvent(s, ending, now);
    else pending.push(id);
  }
  const same = pending.length === state.resyncPending.length && pending.every(id => state.resyncPending.includes(id));
  return same && s === state ? state : { ...s, resyncPending: pending };
}

// What finished and failed before this page was there (/api/queue/outcomes, read whenever the
// stream opens): the same events, through the same reducer, on an empty state. The page adds what
// it heard since the server answered. Nothing is announced a second time
export function recap(state, events) {
  const plan = events.find(e => PLANS.has(e.status) && !state.endedJobs.includes(e.job_id));
  const past = events.filter(e => !PLANS.has(e.status) || e === plan)
    .reduce((s, e) => applyEvent(s, e), initialDownloads());
  const since = (mine, theirs, at) => mine.filter(x => !theirs.some(y => y[at] === x[at] && y.jobId === x.jobId));
  const done = since(state.completedItems, past.completedItems, 'completedAt');
  const failed = since(state.failedItems, past.failedItems, 'failedAt');
  const s = { ...state,
    completedItems: [...done, ...past.completedItems].slice(0, COMPLETED_ITEMS_KEEP),
    failedItems: [...failed, ...past.failedItems].slice(0, FAILED_ITEMS_KEEP),
    failedCount: Math.max(state.failedCount, past.failedCount + failed.length) };
  // The running sync's or playlist's list, unless this page already shows one
  if (!plan || state.syncPlan || state.playlistItems || state.playlistActive) return s;
  const ofPlan = done.filter(x => x.jobId === plan.job_id);
  return { ...s, syncPlan: past.syncPlan, playlistJobId: past.playlistJobId, toldJobId: past.toldJobId, playlistTotalCount: past.playlistTotalCount,
    playlistItems: ofPlan.reduce(withoutFinished, past.playlistItems),
    playlistCompletedCount: past.playlistCompletedCount + ofPlan.length,
    jobItemsDone: { ...s.jobItemsDone, [plan.job_id]: (past.jobItemsDone[plan.job_id] || 0) + ofPlan.length } };
}

export function applyEvent(state, data, now = Date.now()) {
  if (data && data.at) now = data.at * 1000;   // when it happened, also when it's told again
  // A mellowdlp:// link (the desktop app): the Feed analyzes it, nothing else changes
  if (data && data.status === 'open_link') {
    return { ...state, effects: [...state.effects, { type: 'open_link', url: data.url }] };
  }
  const jobId = data.job_id || null;
  const isPrimary = state.primaryJob === null || jobId === null || jobId === state.primaryJob;
  const fx = [];
  let s = state;

  if (TERMINAL.has(data.status) && jobId) {
    // One ending per job: a resync may have ended it before its own event came
    if (s.endedJobs.includes(jobId)) return state;
    s = { ...s, endedJobs: [jobId, ...s.endedJobs].slice(0, ENDED_JOBS_KEEP) };
  }
  // Progress buffered behind a resync that ended the job must not revive it
  if (PROGRESS.has(data.status) && jobId && s.endedJobs.includes(jobId)) return state;

  switch (data.status) {
    case 'starting':
      if (s.primaryJob === null) {
        // The job id is what CANCEL stops: without it, a download that hasn't
        // sent progress yet (a clip ffmpeg is still cutting) cancelled them all
        s = { ...s, primaryJob: jobId || '_single', seenVideoIds: [],
          dlState: { status: 'starting', pct: 0, ...(jobId ? { job_id: jobId } : {}) } };
      }
      s = { ...s, appState: 'downloading' };
      break;

    case 'downloading': {
      // Sent just before PAUSE took hold, or told again to a page opened since: nothing moves
      if (s.isPaused) data = { ...data, ...STANDING, paused: true };
      s = { ...s, appState: 'downloading', speedHistory: [...s.speedHistory.slice(1), data.speed || 0] };
      if (jobId) {
        s.activeJobs = { ...s.activeJobs, [jobId]: {
          pct: data.pct, speed: data.speed, eta: data.eta,
          title: data.current_item_title || data.filename,
          thumb: data.current_item_thumb,
          label: data.job_label, type: data.job_type,
        } };
      }
      if (s.primaryJob === null && jobId) s.primaryJob = jobId;
      if (isPrimary) s.dlState = data;
      // An imported link shows as its URL until the download names it
      const first = s.playlistItems && s.playlistItems[0];
      if (data.current_item_title && first && first.url && first.title === first.url) {
        s.playlistItems = [{ ...first, title: data.current_item_title, thumbnail: data.current_item_thumb || first.thumbnail },
          ...s.playlistItems.slice(1)];
      }
      break;
    }

    case 'processing':
      if (isPrimary) {
        s = { ...s, appState: 'processing',
          dlState: s.dlState ? { ...s.dlState, status: 'processing' } : { status: 'processing', pct: 100 } };
      }
      break;

    case 'sync_plan':
      // A sync read its playlists: the Queue lists what it will download (and
      // what the folder already has), unless a Feed playlist or another job
      // holds the list
      if (!isPrimary || s.playlistActive || (isTold(s) && !s.syncPlan)) return state;
      s = { ...s,
        syncPlan: { jobId, name: syncName(data.job_label), total: data.total || 0, have: data.have || 0,
          new: data.new || 0, haveItems: data.have_items || [], failed: (data.failed_playlists || []).length },
        playlistItems: (data.items || []).map(i => ({ ...i, selected: true })), playlistJobId: jobId, toldJobId: jobId,
        playlistTotalCount: data.new || 0, playlistCompletedCount: 0 };
      break;

    case 'playlist_plan':
      // What a Feed playlist still has to download, for a page without a list: reloaded or opened
      // while it runs (recap), or the app was restarted and the job resumed
      if (!isPrimary || s.playlistActive || s.playlistItems || s.syncPlan) return state;
      s = { ...s, playlistItems: (data.items || []).map(i => ({ ...i, selected: true })), playlistJobId: jobId, toldJobId: jobId,
        playlistTotalCount: data.total || 0, playlistCompletedCount: data.done || 0 };
      break;

    case 'item_done': {
      const vid = data.video_id;
      if (vid && s.seenVideoIds.includes(vid)) return state;
      // The list and its "3 / 12" belong to one job: a download beside it isn't one of its items
      if (!s.playlistJobId || !jobId || jobId === s.playlistJobId) {
        const playlistItems = withoutFinished(s.playlistItems, data);
        // A resumed playlist says so again of the files it finds there: counted before, not in its list
        const again = isTold(s) && !s.syncPlan && playlistItems === s.playlistItems && !!playlistItems && playlistItems.length > 0;
        s = { ...s, playlistItems, playlistCompletedCount: s.playlistCompletedCount + (again ? 0 : 1) };
      } else s = { ...s };
      if (jobId) s.jobItemsDone = { ...s.jobItemsDone, [jobId]: (s.jobItemsDone[jobId] || 0) + 1 };
      if (vid) s.seenVideoIds = [...s.seenVideoIds, vid];
      if (!(vid && s.completedItems.some(x => x.video_id === vid))) {
        s.completedItems = [{ video_id: vid, title: data.title, thumbnail: data.thumbnail, jobId, completedAt: now },
          ...s.completedItems].slice(0, COMPLETED_ITEMS_KEEP);
      }
      break;
    }

    case 'item_saved': {
      // The file an item ended up as (after conversion): the job's newest
      // finished item that has none yet
      const i = s.completedItems.findIndex(x => x.jobId === jobId && !x.file_path);
      if (i < 0) return state;
      const completedItems = s.completedItems.slice();
      completedItems[i] = { ...completedItems[i], file_path: data.file_path, file_size: data.file_size };
      s = { ...s, completedItems };
      break;
    }

    case 'paused':
      // No more progress comes: the last speed and time left stayed on every page and status bar
      s = { ...s, isPaused: true, pausedCount: 1, dlState: s.dlState && { ...s.dlState, ...STANDING, paused: true },
        activeJobs: Object.fromEntries(Object.entries(s.activeJobs).map(([id, job]) => [id, { ...job, ...STANDING }])),
        speedHistory: [...s.speedHistory.slice(1), 0] };
      break;

    case 'resumed':
      s = { ...s, isPaused: false, pausedCount: 0, dlState: s.dlState && { ...s.dlState, paused: false } };
      break;

    case 'item_failed':
      s = { ...s, failedCount: s.failedCount + 1,
        failedItems: [{ ...failure(data, jobId, now), title: failedLine(data) || t('notify.unknownItem') },
          ...s.failedItems].slice(0, FAILED_ITEMS_KEEP) };
      break;

    case 'retried': {
      // It runs again: back in FAILED only if it fails again. No `url`: the whole job
      const failedItems = s.failedItems.filter(x => x.jobId !== jobId || (data.url && x.url !== data.url));
      s = { ...s, failedItems, failedCount: Math.max(0, s.failedCount - (s.failedItems.length - failedItems.length)) };
      break;
    }

    case 'complete': {
      const itemsDone = (jobId && s.jobItemsDone[jobId]) || 0;
      s = { ...s, activeJobs: withoutJob(s.activeJobs, jobId), jobItemsDone: withoutJob(s.jobItemsDone, jobId) };
      const summary = data.job_type === 'sync' && data.sync_summary;
      if (summary) {
        // Every sync says how it went, the periodic ones too; only new files
        // are worth a sound and a desktop notification
        const body = syncSummaryText(syncName(data.job_label), summary) + (data.warning ? ' — ' + data.warning : '');
        fx.push({ type: 'notify', title: t(summary.new > 0 ? 'notify.syncDone' : 'notify.syncUpToDate'), body,
          kind: data.warning ? 'warn' : 'success' });
        if (summary.new > 0) fx.push({ type: 'chime' }, { type: 'desktop', title: t('notify.syncDoneDesktop'), body });
      } else {
        fx.push({ type: 'chime' });
        fx.push(data.warning
          // Saved, but not the way it was asked for (e.g. no ffmpeg to convert)
          ? { type: 'notify', title: t('notify.withLimits'), body: data.warning, kind: 'warn', file: data.file_path }
          : { type: 'notify', title: t('notify.done'), body: data.title || t('notify.saved'), kind: 'success', file: data.file_path });
        fx.push({ type: 'desktop', title: t('notify.doneDesktop'), body: data.title || '' });
      }
      fx.push({ type: 'refreshStats' }, { type: 'refreshVault' });
      s = withoutPlan(s, jobId);
      if (isPrimary) {   // a background job finishing leaves the main panel alone
        s = { ...endPrimary(s, 'idle'), syncJobLabel: null,
          speedHistory: [...s.speedHistory.slice(1), 0], playlistItems: null };
        if (s.playlistActive) {
          s.playlistActive = false;
          fx.push({ type: 'victory', sync: !!data.library_id,
            name: s.currentPlaylist.name, count: s.currentPlaylist.count });
          break;
        }
      }
      // A vault sync (SYNC NOW, auto-sync, SYNC ALL) starts without the
      // Feed: celebrate it when it brought something new
      if (data.job_type === 'sync' && itemsDone > 0) {
        fx.push({ type: 'victory', sync: true, name: syncName(data.job_label), count: itemsDone });
      }
      break;
    }

    case 'error': {
      const item = failure(data, jobId, now);
      s = { ...s, activeJobs: withoutJob(s.activeJobs, jobId), jobItemsDone: withoutJob(s.jobItemsDone, jobId),
        // (one a recap brought while the stream was down is there already)
        ...(jobId && s.failedItems.some(x => x.wholeJob && x.jobId === jobId) ? {}
          : { failedCount: s.failedCount + 1, failedItems: [item, ...s.failedItems].slice(0, FAILED_ITEMS_KEEP) }) };
      if (data.title) {
        // The backend recognised the error: plain words and the fix
        fx.push({ type: 'notify', title: data.title, body: data.hint, kind: 'error', action: data.action });
      } else {
        // Extraction failures usually mean yt-dlp is outdated — offer the fix
        // (unless the backend already pinned it on the missing ffmpeg)
        const noFfmpeg = data.code === 'ffmpeg_missing';
        const breakage = !noFfmpeg && BREAKAGE_RE.test(item.title);
        fx.push({ type: 'notify', title: t('common.error'), kind: 'error',
          body: breakage ? t('notify.outdated', { message: item.title }) : item.title,
          action: breakage ? 'update_ytdlp' : noFfmpeg ? 'get_ffmpeg' : null });
      }
      fx.push({ type: 'desktop', title: data.title || t('notify.failed'), body: data.hint || item.title });
      fx.push({ type: 'refreshStats' });
      if (isPrimary) s = endPrimary(s, 'error');
      s = withoutPlan(s, jobId);
      break;
    }

    case 'cancelled':
      s = { ...s, activeJobs: withoutJob(s.activeJobs, jobId), jobItemsDone: withoutJob(s.jobItemsDone, jobId) };
      if (!data.quiet) fx.push({ type: 'notify', title: t('notify.cancelled'), body: t('notify.stopped'), kind: 'info' });
      if (isPrimary) s = endPrimary(s, 'idle');
      s = withoutPlan(s, jobId);
      break;

    case 'queue_done':
      // The last one finished: its own "Download Complete" already said so
      if (data.count > 1) fx.push({ type: 'notify', title: t('notify.queueDone'), body: t('notify.queueDoneBody', { count: data.count }), kind: 'success' });
      fx.push({ type: 'desktop', title: t('notify.allDone'), body: t('notify.allDoneBody', { count: data.count }) });
      break;

    case 'warning':
      fx.push({ type: 'notify', title: t('notify.headsUp'), body: data.message || '', kind: 'warn',
        action: data.code === 'ffmpeg_missing' ? 'get_ffmpeg' : null });
      break;

    case 'ffmpeg_install':
      // downloading (pct, waiting: no connection for now) → installing → done | error | cancelled;
      // the status bar shows it
      if (data.stage === 'done') {
        s = { ...s, ffmpegInstall: null };
        fx.push({ type: 'notify', title: t('notify.ffmpegInstalled'), body: data.detail || ('ffmpeg ' + (data.version || '')), kind: 'success' });
        fx.push({ type: 'refreshStats' });
      } else if (data.stage === 'error') {
        s = { ...s, ffmpegInstall: null };
        fx.push({ type: 'notify', title: t('notify.ffmpegFailed'), body: data.message || '', kind: 'error', action: 'get_ffmpeg' });
      } else if (data.stage === 'cancelled') {
        s = { ...s, ffmpegInstall: null };
      } else {
        s = { ...s, ffmpegInstall: { stage: data.stage, pct: data.pct || 0, version: data.version || '', ...(data.waiting && { waiting: true }) } };
      }
      break;

    case 'app_update':
      // downloading (pct, waiting: no connection for now) → installing → restarting; the app then closes
      if (data.stage === 'error') {
        s = { ...s, appUpdate: null };
        fx.push({ type: 'notify', title: t('notify.updateFailed'), body: data.message || '', kind: 'error', action: 'open_release' });
      } else {
        s = { ...s, appUpdate: { stage: data.stage, pct: data.pct || 0, version: data.version || '', ...(data.waiting && { waiting: true }) } };
      }
      break;

    case 'ytdlp_updated':
      fx.push(data.ok
        ? { type: 'notify', title: t(data.restart_required ? 'notify.restartToFinish' : 'notify.updated'),
          body: data.message || t('notify.ytdlpUpdated'), kind: 'success' }
        : { type: 'notify', title: t('notify.ytdlpFailed'), body: data.message || '', kind: 'error' });
      fx.push({ type: 'refreshStats' });
      break;

    default:
      return state;
  }
  return fx.length ? { ...s, effects: [...s.effects, ...fx] } : s;
}
