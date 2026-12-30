/* @jsxRuntime classic */
/* @jsx React.createElement */
/* @jsxFrag React.Fragment */
/* global React, ReactDOM */
// App root — page routing, SSE event hub, global state, cross-cutting UX
// (clipboard watcher, keyboard shortcuts, title progress, completion chime).
'use strict';

import { API } from './lib/api.js';
import { onFileProblem, openFile, openFolder } from './lib/files.js';
import { applyTheme, fmtPct, jobName, jobTypeName } from './lib/util.js';
import { everyWhileVisible, useLanguage } from './lib/hooks.js';
// Registers the languages and applies the one last used, before the first render
import { applyLanguage } from './i18n/index.js';
import { t, tp } from './lib/i18n.js';
import {
  CLIPBOARD_URL_RE,
  NOTIF_ACTION_TIMEOUT_MS,
  NOTIF_MAX_TIMEOUT_MS,
  NOTIF_READ_MS_PER_CHAR,
  NOTIF_TIMEOUT_MS,
  PAGE_ORDER,
  RESYNC_POLL_MS,
  EVENT_BATCH_MS,
  STATS_POLL_ACTIVE_MS,
  STATS_POLL_IDLE_MS,
  APP_UPDATE_POLL_MS,
  UPDATE_CHECK_EVERY_MS,
  UPDATE_CHECK_STORAGE_KEY,
  VICTORY_AUTO_DISMISS_MS,
  VICTORY_FADE_MS,
} from './lib/constants.js';
import { playCompletionChime } from './lib/sound.js';
import { inOurWords } from './lib/server-text.js';
import { downloadsReducer, initialDownloads, isTold } from './lib/downloads.js';
import { MASCOT_VICTORY_SAFE } from './lib/mascots.js';
import { Modal, Notif, AppUpdateOverlay, WhatsNewModal } from './components/common.jsx';
import { themeSlots } from './themes/slots.jsx';
import { FeedPage } from './pages/feed.jsx';
import { QueuePage } from './pages/queue.jsx';
import { VaultPage } from './pages/vault.jsx';
import { AnalyticsPage } from './pages/analytics.jsx';
import { SignalApiPage } from './pages/signal.jsx';
import { ConfigPage } from './pages/config.jsx';
import { AddVaultModal } from './components/vault-modals.jsx';
import { Tour } from './components/tour.jsx';
import { tourIdFor, tourSteps } from './lib/tours.js';

// [the key, or its name's key in gui/i18n; what it does], under app.shortcuts
const KEYBOARD_SHORTCUTS = [
  ['1 – 6', 'pages'], ['G', 'guide'], ['?', 'help'], ['escKey', 'esc'], ['enterKey', 'enter'], ['pasteKey', 'paste'],
];
const shortcutKey = key => (key.endsWith('Key') ? t('app.shortcuts.' + key) : key);

function ShortcutHelpOverlay({ onClose }) {
  return (
    <Modal title={t('app.shortcuts.title')} onClose={onClose} footer={
      <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
    }>
      <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
        {KEYBOARD_SHORTCUTS.map(([key, desc]) => (
          <div key={key} style={{ display: 'flex', gap: 14, padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
            <span style={{ color: 'var(--accent)', minWidth: 90 }}>{shortcutKey(key)}</span>
            <span style={{ color: 'var(--t2)' }}>{t('app.shortcuts.' + desc)}</span>
          </div>
        ))}
      </div>
    </Modal>
  );
}

// OPEN FILE / FOLDER buttons for a "Download Complete" toast
function fileActions(path) {
  return [
    { label: t('notify.openFile'), primary: true, onClick: () => openFile(path) },
    { label: t('notify.folder'), onClick: () => openFolder(path) },
  ];
}

// The current page's DOM lives in one node the App keeps (`pageHost`) and renders the page
// into through a portal; the theme's PageFrame only gets this slot, which moves that node
// into the frame. A theme switch that changes the frame (Classic ↔ Tactical) then moves the
// page instead of remounting it, so its hook keeps its state (unsaved Config edits too).
// `display: contents` keeps both wrappers out of the layout.
function PageSlot({ host }) {
  const ref = React.useRef(null);
  React.useLayoutEffect(() => {
    const slot = ref.current;
    slot.appendChild(host);
    return () => { if (host.parentNode === slot) slot.removeChild(host); };
  }, [host]);
  return <div ref={ref} className="page-slot" style={{ display: 'contents' }} />;
}

function App() {
  // The theme's loading screen is the one start screen, in the desktop app too (its window
  // only shows the theme's background while the backend starts: src-tauri/src/theme.rs)
  const [loading, setLoading] = React.useState(true);
  const [page, setPage] = React.useState('feed');
  const pageHost = React.useMemo(() => {
    const el = document.createElement('div');
    el.className = 'page-host';
    el.style.display = 'contents';
    return el;
  }, []);
  // Everything the server's progress events drive (gui/lib/downloads.js)
  const [dl, dispatch] = React.useReducer(downloadsReducer, undefined, initialDownloads);
  const {
    appState, dlState, activeJobs, speedHistory, playlistItems, completedItems, failedItems,
    playlistTotalCount, playlistCompletedCount, failedCount, isPaused, pausedCount, syncJobLabel,
    syncPlan, playlistJobId, appUpdate, ffmpegInstall, endedJobs,
  } = dl;
  // setState-style setters for the pages (stable: dispatch never changes)
  const setters = React.useMemo(() => {
    const set = key => value => dispatch({ type: 'set', key, value });
    return {
      setPlaylistItems: set('playlistItems'), setCompletedItems: set('completedItems'),
      setFailedItems: set('failedItems'), setFailedCount: set('failedCount'),
      setSyncJobLabel: set('syncJobLabel'), setPlaylistJobId: set('playlistJobId'),
    };
  }, []);
  const { setPlaylistItems, setCompletedItems, setFailedItems, setFailedCount, setSyncJobLabel, setPlaylistJobId } = setters;
  // CLEAR: the server forgets them too, or a reload brought them back
  const clearOutcomes = React.useCallback(which => {
    if (which === 'failed') { setFailedItems([]); setFailedCount(0); } else setCompletedItems([]);
    API.post('/api/queue/outcomes/clear', { which }).catch(() => {});
  }, [setCompletedItems, setFailedItems, setFailedCount]);
  const [stats, setStats] = React.useState({});
  const [sysInfo, setSysInfo] = React.useState({});
  const [config, setConfig] = React.useState({});
  const [notif, setNotif] = React.useState(null);
  const [vaultFolders, setVaultFolders] = React.useState([]);
  const [selectedVaultFolder, setSelectedVaultFolder] = React.useState(null);
  const [addVaultModal, setAddVaultModal] = React.useState(false);
  const [showVictory, setShowVictory] = React.useState(false);
  const [victoryDismissing, setVictoryDismissing] = React.useState(false);
  const [victoryData, setVictoryData] = React.useState(null);
  const [restorableJobs, setRestorableJobs] = React.useState(null);
  const [appUpdateOffer, setAppUpdateOffer] = React.useState(null);   // a newer MellowDLP (check-app-update)
  const [ytdlpOffer, setYtdlpOffer] = React.useState(null);           // a newer yt-dlp (check-ytdlp-update)
  const [whatsNew, setWhatsNew] = React.useState(null);               // {current, entries} to show
  const toastedVersion = React.useRef(null);
  const [clipboardSuggestion, setClipboardSuggestion] = React.useState(null);
  const [shortcutHelp, setShortcutHelp] = React.useState(false);
  const [tourId, setTourId] = React.useState(null);
  // GUIDE: the tour of the page on screen (the vault has one per view)
  const startGuide = React.useCallback(() => {
    setShortcutHelp(false);
    setTourId(tourIdFor(page, !!selectedVaultFolder));
  }, [page, selectedVaultFolder]);
  const closeGuide = React.useCallback(() => setTourId(null), []);
  const startGuideRef = React.useRef(startGuide);
  startGuideRef.current = startGuide;
  React.useEffect(() => { setTourId(null); }, [page]);
  const configRef = React.useRef(config);
  const notifTimer = React.useRef(null);
  const victoryTimer = React.useRef(null);
  const lastClipboardRef = React.useRef('');

  React.useEffect(() => { configRef.current = config; }, [config]);

  const showNotif = React.useCallback((title, body, type = 'info', actions = null) => {
    setNotif({ title, body, type, actions });
    if (notifTimer.current) clearTimeout(notifTimer.current);
    const base = actions ? NOTIF_ACTION_TIMEOUT_MS : NOTIF_TIMEOUT_MS;
    const reading = String(body || '').length * NOTIF_READ_MS_PER_CHAR;
    notifTimer.current = setTimeout(() => setNotif(null), Math.min(Math.max(base, reading), NOTIF_MAX_TIMEOUT_MS));
  }, []);

  // GET FFMPEG: download, check and install it (progress: ffmpeg_install events)
  const installFfmpeg = React.useCallback(() => {
    setNotif(null);     // the offer to get it: a second click there would only say it's running
    API.post('/api/ffmpeg/install', {}).catch(err => showNotif(t('notify.ffmpegFailed'), err.message, 'error'));
  }, [showNotif]);
  const cancelFfmpeg = React.useCallback(() => {
    API.post('/api/ffmpeg/install/cancel', {}).catch(() => {});
  }, []);

  // UPDATE YT-DLP (the toast, the status bar): its outcome comes as a ytdlp_updated event
  const updateYtdlp = React.useCallback(() => {
    setYtdlpOffer(null);
    API.post('/api/update-ytdlp', {}).catch(err => showNotif(t('notify.ytdlpFailed'), err.message, 'error'));
  }, [showNotif]);

  // OPEN, FOLDER and BROWSE, wherever they are: what went wrong, as a toast
  React.useEffect(() => onFileProblem(message => showNotif(t('common.error'), message, 'error')), [showNotif]);

  // Buttons for the fixes the backend can name (errors.py actions)
  const errorActions = React.useCallback((action) => {
    if (action === 'get_ffmpeg') return [{ label: t('notify.getFfmpeg'), primary: true, onClick: installFfmpeg }];
    if (action === 'update_ytdlp') return [{
      label: t('notify.updateYtdlp'), primary: true,
      onClick: updateYtdlp,
    }];
    if (action === 'open_config') return [{ label: t('notify.openConfig'), primary: true, onClick: () => setPage('config') }];
    if (action === 'open_release') return [{
      label: t('notify.releasePage'), primary: true,
      onClick: () => API.post('/api/open-release', {}).catch(() => {}),
    }];
    return null;
  }, [installFfmpeg, updateYtdlp]);

  // No ffmpeg: offer it once per session (the status bar keeps the button)
  const ffmpegOffered = React.useRef(false);
  React.useEffect(() => {
    if (sysInfo.ffmpeg !== false || !sysInfo.ffmpeg_installable || ffmpegOffered.current) return;
    ffmpegOffered.current = true;
    showNotif(t('notify.ffmpegMissing'), t('notify.ffmpegOffer'), 'warn', [
      { label: t('notify.getFfmpeg'), primary: true, onClick: installFfmpeg },
      { label: t('notify.later'), onClick: () => {} },
    ]);
  }, [sysInfo, showNotif, installFfmpeg]);

  // Install the latest MellowDLP and restart (progress: app_update events).
  // Running downloads are saved and offered again, but ask first.
  const installAppUpdate = React.useCallback((force = false) => {
    API.post('/api/app-update/install', { force }).catch(err => {
      if (err.data && err.data.running) {
        showNotif(t('notify.running'), t('notify.runningBody', { count: err.data.running }), 'warn', [
          { label: t('notify.updateNow'), primary: true, onClick: () => installAppUpdate(true) },
          { label: t('notify.later'), onClick: () => {} },
        ]);
      } else {
        showNotif(t('notify.updateFailed'), err.message, 'error');
      }
    });
  }, [showNotif]);

  // UPDATE (status bar, toast): install it here, or open the release page
  // when this copy can't replace itself
  const takeAppUpdate = React.useCallback((offer) => {
    if (offer && offer.can_install) installAppUpdate();
    else API.post('/api/open-release', {}).catch(() => {});
  }, [installAppUpdate]);

  // Is there a newer MellowDLP? The status bar keeps the answer; the toast
  // comes once per version
  const checkAppUpdate = React.useCallback(() => {
    API.get('/api/check-app-update').then(u => {
      if (!u || u.error) return;
      setAppUpdateOffer(u.update_available ? u : null);
      if (u.update_available && toastedVersion.current !== u.latest) {
        toastedVersion.current = u.latest;
        // When this copy can't replace itself, say why (GET IT opens the release page)
        const why = !u.can_install && u.install_note ? ' ' + u.install_note : '';
        showNotif(t('notify.appAvailable', { version: u.latest }), t('notify.appCurrent', { version: u.current }) + why, 'info', [
          { label: t(u.can_install ? 'notify.updateRestart' : 'notify.getIt'), primary: true, onClick: () => takeAppUpdate(u) },
        ]);
      }
    }).catch(() => {});
  }, [showNotif, takeAppUpdate]);

  // System notification when the window is in the background (opt-in in Config)
  const desktopNotify = React.useCallback((title, body) => {
    if (!configRef.current.desktop_notifications) return;
    if (document.hasFocus() || typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
    try { new Notification(title, { body: body || '' }); } catch {}
  }, []);

  // Paste or drop a link anywhere: jump to the Feed and analyze it
  React.useEffect(() => {
    const isTyping = (el) => {
      const tag = ((el && el.tagName) || '').toLowerCase();
      return tag === 'input' || tag === 'textarea' || tag === 'select' || (el && el.isContentEditable);
    };
    const offer = (text) => {
      const u = (text || '').trim().split(/\s+/)[0];
      if (!CLIPBOARD_URL_RE.test(u)) return false;
      lastClipboardRef.current = u;
      setClipboardSuggestion({ url: u, ts: Date.now() });
      setPage('feed');
      return true;
    };
    const onPaste = (e) => {
      if (isTyping(e.target)) return;
      if (offer(e.clipboardData && e.clipboardData.getData('text'))) e.preventDefault();
    };
    const hasLink = (e) => {
      const types = Array.from((e.dataTransfer && e.dataTransfer.types) || []);
      return !types.includes('Files') && (types.includes('text/uri-list') || types.includes('text/plain'));
    };
    const onDragOver = (e) => { if (hasLink(e)) e.preventDefault(); };
    const onDrop = (e) => {
      if (!hasLink(e)) return;
      const dt = e.dataTransfer;
      if (offer(dt.getData('text/uri-list') || dt.getData('text/plain'))) e.preventDefault();
    };
    window.addEventListener('paste', onPaste);
    window.addEventListener('dragover', onDragOver);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('paste', onPaste);
      window.removeEventListener('dragover', onDragOver);
      window.removeEventListener('drop', onDrop);
    };
  }, []);

  const refreshStats = React.useCallback(() => {
    API.get('/api/stats').then(setStats).catch(() => {});
    API.get('/api/system').then(setSysInfo).catch(() => {});
  }, []);

  const refreshVault = React.useCallback((basePath) => {
    const path = basePath || config.output_dir;
    const url = path ? '/api/vault?path=' + encodeURIComponent(path) : '/api/vault';
    API.get(url)
      .then(d => setVaultFolders(d.folders || []))
      .catch(() => {});
  }, [config.output_dir]);

  // Jobs that were running or queued when the app last exited
  React.useEffect(() => {
    API.get('/api/queue/restorable')
      .then(d => { if (d.jobs && d.jobs.length) setRestorableJobs(d.jobs); })
      .catch(() => {});
  }, []);

  // The theme follows config ui_theme (Config → APPEARANCE changes it live); before the config has
  // loaded, index.html's early script has applied the one remembered in localStorage
  // `theme` is the one applied: the sidebar and status-bar graphs redraw with its colours once it is
  const [theme, setTheme] = React.useState(() => document.documentElement.dataset.theme || '');
  React.useEffect(() => {
    if (config.ui_theme !== undefined) setTheme(applyTheme(config.ui_theme));
  }, [config.ui_theme]);
  // The words follow config ui_language (Config → APPEARANCE): every page re-renders in the new one at once
  useLanguage();
  React.useEffect(() => {
    if (config.ui_language !== undefined) applyLanguage(config.ui_language);
  }, [config.ui_language]);
  // The window's parts for this theme: its own components where it has them (gui/themes/slots.jsx)
  const S = React.useMemo(() => themeSlots(theme), [theme]);
  // The desktop app's frameless window: the page draws its title bar (slot TitleBar)
  const customFrame = sysInfo.window_frame === 'custom';
  React.useEffect(() => {
    document.documentElement.classList.toggle('has-titlebar', customFrame);
  }, [customFrame]);
  const windowOp = React.useCallback((op) => { API.post('/api/window', { op }).catch(() => {}); }, []);

  // Initial load: stats, config, vault — then the once-a-day yt-dlp check
  React.useEffect(() => {
    refreshStats();
    API.get('/api/config').then(c => {
      setConfig(c);
      if (c.output_dir) {
        API.get('/api/vault?path=' + encodeURIComponent(c.output_dir))
          .then(d => setVaultFolders(d.folders || []))
          .catch(() => {});
      }
      // Just updated? The notes since the version last seen, once
      API.get('/api/whats-new').then(w => { if (w.show) setWhatsNew(w); }).catch(() => {});
      if (c.update_check_on_launch !== false) {
        checkAppUpdate();
        let last = 0;
        try { last = parseInt(localStorage.getItem(UPDATE_CHECK_STORAGE_KEY) || '0', 10) || 0; } catch {}
        if (Date.now() - last > UPDATE_CHECK_EVERY_MS) {
          try { localStorage.setItem(UPDATE_CHECK_STORAGE_KEY, String(Date.now())); } catch {}
          API.get('/api/check-ytdlp-update').then(u => {
            if (u && u.update_available) {
              setYtdlpOffer(u);   // the status bar keeps the offer
              showNotif(t('notify.ytdlpAvailable'), `${u.installed} → ${u.latest}`, 'info', [{
                label: t('notify.updateNow'), primary: true,
                onClick: updateYtdlp,
              }]);
            }
          }).catch(() => {});
        }
      }
    }).catch(() => {});
  }, [refreshStats, showNotif, checkAppUpdate, updateYtdlp]);

  // A release published while the app is open shows up without a restart
  React.useEffect(() => {
    const timer = setInterval(() => {
      if (configRef.current.update_check_on_launch !== false) checkAppUpdate();
    }, APP_UPDATE_POLL_MS);
    return () => clearInterval(timer);
  }, [checkAppUpdate]);

  // Only while the window is visible: each poll is a database query, for numbers nobody sees
  // in a minimised window (shown again, it polls at once)
  React.useEffect(() => everyWhileVisible(
    refreshStats,
    (appState === 'downloading' || appState === 'processing') ? STATS_POLL_ACTIVE_MS : STATS_POLL_IDLE_MS
  ), [appState, refreshStats]);

  // Clipboard watcher: on window focus, suggest analyzing a copied media URL
  React.useEffect(() => {
    const check = () => {
      if (configRef.current.clipboard_watch === false) return;
      API.get('/api/clipboard').then(d => {
        const text = (d.text || '').trim();
        if (!text || text === lastClipboardRef.current) return;
        lastClipboardRef.current = text;
        if (!CLIPBOARD_URL_RE.test(text)) return;
        try { if (sessionStorage.getItem('feed_url') === text) return; } catch {}
        showNotif(t('notify.clipboard'), text, 'info', [{
          label: t('notify.analyze'), primary: true,
          onClick: () => {
            setClipboardSuggestion({ url: text, ts: Date.now() });
            setPage('feed');
          },
        }]);
      }).catch(() => {});
    };
    window.addEventListener('focus', check);
    return () => window.removeEventListener('focus', check);
  }, [showNotif]);

  // Keyboard shortcuts (ignored while typing in a field)
  React.useEffect(() => {
    const handler = (e) => {
      const tag = ((e.target && e.target.tagName) || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable)) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const num = parseInt(e.key, 10);
      if (num >= 1 && num <= PAGE_ORDER.length) {
        setPage(PAGE_ORDER[num - 1]);
      } else if (e.key === 'g' || e.key === 'G') {
        startGuideRef.current();
      } else if (e.key === '?') {
        setShortcutHelp(s => !s);
      } else if (e.key === 'Escape') {
        setShortcutHelp(false);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  // Live progress in the window title
  React.useEffect(() => {
    if (appState === 'downloading' && dlState && dlState.pct !== undefined) {
      document.title = `▼ ${fmtPct(dlState.pct || 0, 0)} — MellowDLP`;
    } else if (appState === 'processing') {
      document.title = t('app.titleProcessing');
    } else {
      document.title = 'MellowDLP';
    }
  }, [appState, dlState]);

  // ── SSE event hub ────────────────────────────────────────────────────────────
  // Events sent while the stream was down are lost: every (re)connect, and a
  // poll while something shows as running, re-reads the job list so a job
  // that ended meanwhile doesn't leave the page on "downloading"
  // Messages are applied in batches (EVENT_BATCH_MS): a sync sends five per
  // item, and one render each kept the window busy half the time
  const eventBatch = React.useRef({ list: [], timer: null });
  const flushEvents = React.useCallback(() => {
    const batch = eventBatch.current;
    clearTimeout(batch.timer);
    batch.timer = null;
    if (!batch.list.length) return;
    const list = batch.list;
    batch.list = [];
    dispatch({ type: 'events', list, now: Date.now() });
  }, []);
  const resyncJobs = React.useCallback(() => {
    API.get('/api/queue/status')
      .then(d => {
        flushEvents();   // what came before the list answered goes first
        dispatch({ type: 'resync', jobs: d.jobs || [], now: Date.now() });
      })
      .catch(() => {});
  }, [flushEvents]);
  React.useEffect(() => {
    const es = new EventSource('/api/progress');
    const batch = eventBatch.current;
    es.onopen = () => {
      // What finished and failed while this page wasn't listening, a reload included
      API.get('/api/queue/outcomes').then(d => { flushEvents(); dispatch({ type: 'recap', events: (d.events || []).map(inOurWords) }); })
        .catch(() => {});
      resyncJobs();
    };
    es.onmessage = (e) => {
      let data;
      try { data = JSON.parse(e.data); } catch { return; }
      if (data.status === 'ping') return;
      batch.list.push(inOurWords(data));
      // A timer, not an animation frame: a minimised window draws no frames,
      // and a sync's end must still notify there
      if (batch.timer === null) batch.timer = setTimeout(flushEvents, EVENT_BATCH_MS);
    };
    es.onerror = () => {};
    return () => { es.close(); flushEvents(); };
  }, [resyncJobs, flushEvents]);
  const showsRunning = appState === 'downloading' || appState === 'processing' || Object.keys(activeJobs).length > 0;
  React.useEffect(() => {
    if (!showsRunning) return undefined;
    const t = setInterval(resyncJobs, RESYNC_POLL_MS);
    return () => clearInterval(t);
  }, [showsRunning, resyncJobs]);

  // Run what the events asked for (toasts, chime, refreshes, celebration)
  const celebrate = React.useCallback((fx) => {
    const enabled = fx.sync ? configRef.current.ui_victory_sync !== false
      : configRef.current.ui_victory_animation !== false;
    if (!enabled || !MASCOT_VICTORY_SAFE) return;
    setVictoryData({ playlistName: fx.name, itemCount: fx.count });
    setVictoryDismissing(false);
    setShowVictory(true);
    if (victoryTimer.current) clearTimeout(victoryTimer.current);
    victoryTimer.current = setTimeout(() => {
      setVictoryDismissing(true);
      setTimeout(() => { setShowVictory(false); setVictoryDismissing(false); }, VICTORY_FADE_MS);
    }, VICTORY_AUTO_DISMISS_MS);
  }, []);

  React.useEffect(() => {
    const effects = dl.effects;
    if (!effects.length) return;
    for (const fx of effects) {
      if (fx.type === 'notify') {
        showNotif(fx.title, fx.body, fx.kind, fx.file ? fileActions(fx.file) : errorActions(fx.action));
      } else if (fx.type === 'desktop') {
        desktopNotify(fx.title, fx.body);
      } else if (fx.type === 'chime') {
        if (configRef.current.completion_sound) playCompletionChime();
      } else if (fx.type === 'refreshStats') {
        refreshStats();
      } else if (fx.type === 'refreshVault') {
        refreshVault();
      } else if (fx.type === 'victory') {
        celebrate(fx);
      } else if (fx.type === 'open_link') {
        setClipboardSuggestion({ url: fx.url, ts: Date.now() });
        setPage('feed');
      }
    }
    dispatch({ type: 'effects_done', count: effects.length });
  }, [dl.effects, showNotif, errorActions, desktopNotify, refreshStats, refreshVault, celebrate]);

  const switchPage = React.useCallback((p) => setPage(p), []);

  const titleBar = customFrame ? (
    <S.TitleBar onWindowOp={windowOp}
      progress={appState === 'downloading' && dlState ? { pct: dlState.pct, paused: isPaused } : null} />
  ) : null;

  if (loading) {
    return <>{titleBar}<S.LoadingScreen onReady={() => setLoading(false)} /></>;
  }

  return (
    <>
    {titleBar}
    <div className="app">
      <S.Sidebar
        page={page}
        setPage={setPage}
        appState={appState}
        stats={stats}
        speedHistory={speedHistory}
        theme={theme}
        sysInfo={sysInfo}
      />

      <div className="main">
        <S.TopBar page={page} onGuide={startGuide} />

        <S.PageFrame page={page}><PageSlot host={pageHost} /></S.PageFrame>

        {ReactDOM.createPortal(<>
        {page === 'feed' && (
          <FeedPage
            View={S.pages.feed}
            dlState={dlState}
            endedJobs={endedJobs}
            stats={stats}
            sysInfo={sysInfo}
            refreshStats={refreshStats}
            showNotif={showNotif}
            switchPage={switchPage}
            config={config}
            setConfig={setConfig}
            suggestedUrl={clipboardSuggestion}
            onSuggestedConsumed={() => setClipboardSuggestion(null)}
            onPlaylistDownload={(count, name) => { clearOutcomes('failed'); dispatch({ type: 'playlist_started', name, count }); }}
            playlistItems={playlistItems}
            setPlaylistItems={setPlaylistItems}
            completedItems={completedItems}
            failedItems={failedItems}
            playlistTotalCount={playlistTotalCount}
            playlistCompletedCount={playlistCompletedCount}
            isPaused={isPaused}
            syncJobLabel={syncJobLabel}
            syncPlan={syncPlan}
            playlistJobId={playlistJobId}
            setPlaylistJobId={setPlaylistJobId}
            listIsTold={isTold(dl)}
            onPause={() => API.post('/api/download/pause', {}).catch(() => {})}
            onResume={() => API.post('/api/download/resume', {}).catch(() => {})}
            onClearCompleted={() => clearOutcomes('completed')}
            errorActions={errorActions}
          />
        )}
        {page === 'queue' && (
          <QueuePage
            View={S.pages.queue}
            dlState={dlState}
            showNotif={showNotif}
            activeJobs={activeJobs}
            playlistItems={playlistItems}
            setPlaylistItems={setPlaylistItems}
            completedItems={completedItems}
            failedItems={failedItems}
            playlistTotalCount={playlistTotalCount}
            playlistCompletedCount={playlistCompletedCount}
            isPaused={isPaused}
            pausedCount={pausedCount}
            failedCount={failedCount}
            syncJobLabel={syncJobLabel}
            syncPlan={syncPlan}
            playlistJobId={playlistJobId}
            onPause={() => API.post('/api/download/pause', {}).catch(() => {})}
            onResume={() => API.post('/api/download/resume', {}).catch(() => {})}
            onClearCompleted={() => clearOutcomes('completed')}
            onClearFailed={() => clearOutcomes('failed')}
          />
        )}
        {page === 'vault' && (
          <VaultPage
            View={S.pages.vault}
            vaultFolders={vaultFolders}
            selectedFolder={selectedVaultFolder}
            setSelectedFolder={setSelectedVaultFolder}
            config={config}
            setConfig={setConfig}
            showNotif={showNotif}
            onAddVault={() => setAddVaultModal(true)}
            onRefreshVault={refreshVault}
            isDownloading={!!(dlState && dlState.status !== 'complete' && dlState.status !== 'error')}
            onSyncStart={setSyncJobLabel}
          />
        )}
        {page === 'analytics' && (
          <AnalyticsPage View={S.pages.analytics} stats={stats} refreshStats={refreshStats} showNotif={showNotif} />
        )}
        {page === 'signal' && <SignalApiPage View={S.pages.signal} showNotif={showNotif} />}
        {page === 'config' && (
          <ConfigPage
            View={S.pages.config}
            config={config}
            setConfig={setConfig}
            showNotif={showNotif}
            installAppUpdate={installAppUpdate}
            showWhatsNew={() => API.get('/api/whats-new?all=1').then(setWhatsNew).catch(() => {})}
            installFfmpeg={installFfmpeg} cancelFfmpeg={cancelFfmpeg}
            ffmpegInstall={ffmpegInstall}
            onAppUpdateChecked={u => { if (u && !u.error) setAppUpdateOffer(u.update_available ? u : null); }}
            sysInfo={sysInfo}
            refreshStats={refreshStats}
          />
        )}
        </>, pageHost)}

        <S.StatusBar sysInfo={sysInfo} speedHistory={speedHistory} theme={theme} config={config}
          appUpdate={appUpdateOffer} onAppUpdate={() => takeAppUpdate(appUpdateOffer)}
          ffmpegInstall={ffmpegInstall} onGetFfmpeg={installFfmpeg}
          appState={appState} dlState={dlState} isPaused={isPaused} activeJobs={activeJobs}
          playlistTotalCount={playlistTotalCount} playlistCompletedCount={playlistCompletedCount}
          ytdlpUpdate={ytdlpOffer} onUpdateYtdlp={updateYtdlp} onOpenFolder={openFolder}
          onOpenConfig={() => setPage('config')} />
      </div>

      <Notif notif={notif} dismiss={() => setNotif(null)} />

      {appUpdate && <AppUpdateOverlay update={appUpdate} />}

      {whatsNew && (
        <WhatsNewModal entries={whatsNew.entries} current={whatsNew.current} onClose={() => {
          setWhatsNew(null);
          API.post('/api/whats-new/seen', {}).catch(() => {});
        }} />
      )}

      {showVictory && (
        <S.Victory data={victoryData} dismissing={victoryDismissing} onDismiss={() => {
          if (victoryTimer.current) clearTimeout(victoryTimer.current);
          setVictoryDismissing(true);
          setTimeout(() => { setShowVictory(false); setVictoryDismissing(false); }, VICTORY_FADE_MS);
        }} />
      )}

      {addVaultModal && (
        <AddVaultModal
          config={config}
          onClose={() => setAddVaultModal(false)}
          onSaved={() => { setAddVaultModal(false); refreshVault(); showNotif(t('notify.addedVault'), t('notify.playlistSaved'), 'success'); }}
          showNotif={showNotif}
        />
      )}

      {shortcutHelp && <ShortcutHelpOverlay onClose={() => setShortcutHelp(false)} />}

      {tourId && (
        <Tour key={tourId} name={t('guide.names.' + tourId)}
          steps={tourSteps(tourId, theme)} onClose={closeGuide} />
      )}

      {restorableJobs && (
        <Modal
          title={t('app.resume.title')}
          onClose={() => setRestorableJobs(null)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => {
                API.del('/api/queue/restorable').catch(() => {});
                setRestorableJobs(null);
              }}>{t('app.resume.discard')}</button>
              <button className="btn btn-primary btn-sm" onClick={() => {
                API.post('/api/queue/restore', {})
                  .then(d => showNotif(t('notify.restored'), t('notify.restoredBody', { count: d.restored || 0 }), 'success'))
                  .catch(e => showNotif(t('common.error'), e.message, 'error'));
                setRestorableJobs(null);
              }}>{t('app.resume.resume')}</button>
            </>
          }
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)' }}>
            <div style={{ marginBottom: 8, color: 'var(--t3)' }}>
              {tp('app.resume.intro', { count: restorableJobs.length })}
            </div>
            {restorableJobs.slice(0, 8).map(j => (
              <div key={j.id} style={{ padding: '3px 0', borderBottom: '1px solid var(--border)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                <span style={{ color: 'var(--accent-2)', marginRight: 8 }}>{jobTypeName(j.type || 'feed')}</span>
                <span style={{ color: 'var(--accent)' }}>{jobName(j.label) || j.url}</span>
              </div>
            ))}
            {restorableJobs.length > 8 && (
              <div style={{ padding: '4px 0', color: 'var(--t4)' }}>{tp('app.resume.more', { count: restorableJobs.length - 8 })}</div>
            )}
          </div>
        </Modal>
      )}
    </div>
    </>
  );
}

// ── Mount ─────────────────────────────────────────────────────────────────────

const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(React.createElement(App));
