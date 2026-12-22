// The Config page's logic: its state, effects, API calls and handlers, shared by every theme.
// useConfigPage(props) takes what the App hands the page and returns everything a view
// draws and every handler it calls (the view itself never calls the API).
'use strict';

import { API, authHeaders, download } from '../lib/api.js';
import { fmtBytes } from '../lib/util.js';
import { DEFAULT_THEME, TEMPLATE_PREVIEW_DEBOUNCE_MS, THEMES } from '../lib/constants.js';
import { LANGUAGES, LANGUAGE_AUTO, resolveLanguage, t } from '../lib/i18n.js';
import { systemLanguages } from '../i18n/index.js';

export function useConfigPage(props) {
  const { config, setConfig, showNotif, onAppUpdateChecked, refreshStats } = props;
  const [local, setLocal] = React.useState({ ...config });
  const [updateInfo, setUpdateInfo] = React.useState(null);
  const [appUpdate, setAppUpdate] = React.useState(null);
  const [checkingApp, setCheckingApp] = React.useState(false);
  const [checking, setChecking] = React.useState(false);
  const [updating, setUpdating] = React.useState(false);
  const [vacuuming, setVacuuming] = React.useState(false);
  const [dangerModal, setDangerModal] = React.useState(null);

  // The form follows the saved config, but a change to one setting (picking a theme saves at once)
  // must not wipe what was typed here and not saved yet: an edited key stays unless that key changed
  const prevConfig = React.useRef(config);
  React.useEffect(() => {
    const prev = prevConfig.current;
    prevConfig.current = config;
    setLocal(l => {
      const next = { ...config };
      for (const k of Object.keys(l)) {
        if (l[k] !== prev[k] && config[k] === prev[k]) next[k] = l[k];
      }
      return next;
    });
  }, [config]);

  const set = (key, val) => setLocal(l => ({ ...l, [key]: val }));

  // Only the keys this page edits — sending the whole stale `local` copy
  // clobbered vault_playlists/webhooks changes made since the page mounted
  const CONFIG_PAGE_KEYS = [
    'output_dir', 'filename_template',
    'cookies_browser', 'cookies_browser_profile', 'cookies_file',
    'rate_limit', 'proxy', 'force_ipv4', 'external_downloader',
    'concurrent_fragments', 'sleep_interval', 'retries',
    'write_metadata', 'skip_shorts', 'skip_live', 'sub_langs', 'auto_subs', 'keep_sub_files',
    'sponsorblock_categories',
    'ui_victory_animation', 'ui_victory_sync',
    'default_mode', 'default_quality', 'default_container', 'default_audio_format', 'default_audio_quality',
    'download_workers', 'schedule_start', 'on_queue_done', 'keep_awake', 'auto_sync_enabled', 'auto_sync_default_interval',
    'update_check_on_launch', 'clipboard_watch', 'completion_sound', 'desktop_notifications',
    'run_in_background', 'start_with_system', 'background_notifications', 'auto_sync_time', 'global_shortcut',
    'api_port',
  ];
  const NUMERIC_DEFAULTS = { concurrent_fragments: 4, sleep_interval: 0, retries: 3, download_workers: 1, api_port: 0 };

  const handleSave = () => {
    const toSave = {};
    CONFIG_PAGE_KEYS.forEach(k => {
      if (local[k] === undefined) return;
      let v = local[k];
      if (k in NUMERIC_DEFAULTS) {
        const n = parseInt(v, 10);
        v = Number.isFinite(n) ? n : NUMERIC_DEFAULTS[k];
      }
      toSave[k] = v;
    });
    API.post('/api/config', toSave)
      .then(() => { setConfig(c => ({ ...c, ...toSave })); showNotif(t('config.toast.saved'), t('config.toast.savedText'), 'success'); })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  // APPEARANCE: a theme applies and saves when picked (the App follows config.ui_theme), no SAVE needed
  const currentTheme = THEMES.some(t => t.id === config.ui_theme) ? config.ui_theme : DEFAULT_THEME;
  // Quick picks save one after another, in click order; `saved` is the last theme the server took
  const themeSaves = React.useRef({ chain: Promise.resolve(), pending: 0, last: 0, saved: null });
  const pickTheme = id => {
    if (id === currentTheme) return;
    const s = themeSaves.current;
    if (!s.pending) s.saved = currentTheme;   // nothing on its way: what's shown is what's saved
    s.pending++;
    const pick = ++s.last;
    setConfig(c => ({ ...c, ui_theme: id }));
    s.chain = s.chain
      .then(() => API.post('/api/config', { ui_theme: id }))
      .then(() => { s.saved = id; }, e => {
        // Not saved: if it's still the latest pick, back to the saved theme so the next launch doesn't disagree
        if (pick === s.last) setConfig(c => (c.ui_theme === id ? { ...c, ui_theme: s.saved } : c));
        showNotif(t('common.error'), e.message, 'error');
      })
      .finally(() => { s.pending--; });
  };

  // LANGUAGE: like a theme, applied and saved when picked (the App follows config.ui_language).
  // "auto" = the system's language, which the picker names
  const currentLanguage = config.ui_language || LANGUAGE_AUTO;
  const systemLanguage = (LANGUAGES.find(l => l.id === resolveLanguage(LANGUAGE_AUTO, systemLanguages())) || LANGUAGES[0]).name;
  const pickLanguage = id => {
    if (id === currentLanguage) return;
    const before = currentLanguage;
    setConfig(c => ({ ...c, ui_language: id }));
    API.post('/api/config', { ui_language: id }).catch(e => {
      setConfig(c => (c.ui_language === id ? { ...c, ui_language: before } : c));
      showNotif(t('common.error'), e.message, 'error');
    });
  };

  // Every setting back to the server's defaults (a list kept here missed
  // most of them); vault playlists, schedules, budgets and presets stay
  const handleReset = () => {
    API.post('/api/config/reset', {})
      .then(c => { setLocal(c); setConfig(c); showNotif(t('config.toast.reset'), t('config.toast.resetText'), 'success'); })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  const browseFolder = () => {
    API.post('/api/browse-folder', { initial: local.output_dir || '' }).then(d => {
      if (!d.path) return;
      set('output_dir', d.path);
      // Saved at once, so the rest of the app (status bar OUT, the Feed's default folder) follows now
      API.post('/api/config', { output_dir: d.path })
        .then(() => setConfig(c => ({ ...c, output_dir: d.path })))
        .catch(e => showNotif(t('common.error'), e.message, 'error'));
    }).catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  // What a download would be named with the template being typed
  const [namePreview, setNamePreview] = React.useState(null);
  React.useEffect(() => {
    const template = local.filename_template || '';
    const t = setTimeout(() => {
      API.post('/api/filename-preview', { template })
        .then(d => setNamePreview(d))
        .catch(e => setNamePreview({ ok: false, error: e.message }));
    }, TEMPLATE_PREVIEW_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [local.filename_template]);

  // Reads the cookies with the values on screen, before they are saved
  const [testingCookies, setTestingCookies] = React.useState(false);
  const testCookies = () => {
    setTestingCookies(true);
    API.post('/api/cookies/test', {
      cookies_browser: local.cookies_browser, cookies_browser_profile: local.cookies_browser_profile,
      cookies_file: local.cookies_file,
    })
      .then(d => {
        const yt = d.youtube_signed_in ? t('config.cookies.youtubeIn') : t('config.cookies.youtubeOut');
        if (d.undecryptable) {
          showNotif(t('config.cookies.partly'), t('config.cookies.partlyText', { count: d.count, undecryptable: d.undecryptable, youtube: yt }), 'warn');
        } else if (!d.count) {
          showNotif(t('config.cookies.none'), t('config.cookies.noneText'), 'warn');
        } else {
          showNotif(t('config.cookies.ok'), t('config.cookies.okText', { count: d.count, youtube: yt }), d.youtube_signed_in ? 'success' : 'info');
        }
      })
      .catch(e => {
        const d = e.data || {};
        // The hint says what to do. yt-dlp's own words follow, except where the hint already
        // says it all (encrypted cookies: the raw text repeats a DPAPI error and an issue link)
        const body = !d.hint ? e.message : d.code === 'cookies_encrypted' ? d.hint : d.hint + ' (' + e.message + ')';
        showNotif(d.title || t('config.cookies.unreadable'), body, 'error');
      })
      .finally(() => setTestingCookies(false));
  };

  const browseCookies = () => {
    API.post('/api/browse-file', { filter: '.txt', initial: local.cookies_file || '' })
      .then(d => { if (d.path) set('cookies_file', d.path); });
  };

  const checkUpdate = () => {
    setChecking(true);
    API.get('/api/check-ytdlp-update')
      .then(setUpdateInfo)
      .catch(e => setUpdateInfo({ error: e.message }))
      .finally(() => setChecking(false));
  };

  const checkAppUpdate = () => {
    setCheckingApp(true);
    API.get('/api/check-app-update')
      .then(u => { setAppUpdate(u); if (onAppUpdateChecked) onAppUpdateChecked(u); })
      .catch(e => setAppUpdate({ error: e.message }))
      .finally(() => setCheckingApp(false));
  };

  const doVacuum = () => {
    setVacuuming(true);
    API.post('/api/analytics/vacuum', {})
      .then(d => showNotif(t('config.toast.vacuumed'), t('config.toast.vacuumedText', { size: fmtBytes(d.db_size_bytes) }), 'success'))
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setVacuuming(false));
  };

  const doPurge = () => {
    API.del('/api/history', { all: true })
      .then(d => {
        showNotif(t('config.toast.purged'), t('config.toast.purgedText', { count: d.deleted }), 'success');
        setDangerModal(null);
        if (refreshStats) refreshStats();
        API.get('/api/config').then(c => { setLocal(c); setConfig(c); }).catch(() => {});
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  // ── Backup / restore ────────────────────────────────────────────────────────
  const restoreInputRef = React.useRef(null);
  const [restoring, setRestoring] = React.useState(false);

  const handleRestoreFile = (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    setRestoring(true);
    fetch('/api/backup/restore', { method: 'POST', body: form, headers: authHeaders() })
      .then(r => r.json())
      .then(d => {
        if (d.ok) {
          showNotif(t('config.toast.restored'), t('config.toast.restoredText', { what: (d.restored || []).join(' + ') }), 'success');
          API.get('/api/config').then(c => { setLocal(c); setConfig(c); }).catch(() => {});
          refreshStats && refreshStats();
        } else {
          showNotif(t('config.toast.restoreFailed'), d.error || t('common.unknownError'), 'error');
        }
      })
      .catch(err => showNotif(t('config.toast.restoreFailed'), err.message, 'error'))
      .finally(() => setRestoring(false));
  };

  // Desktop Notifications: switching it on asks for the permission on this click (browsers only
  // prompt from a user action), and switches back off when it isn't given
  const setDesktopNotifications = v => {
    set('desktop_notifications', v);
    if (v && typeof Notification !== 'undefined' && Notification.permission === 'default') {
      Notification.requestPermission().then(p => {
        if (p !== 'granted') { set('desktop_notifications', false); showNotif(t('config.toast.blocked'), t('config.toast.blockedText'), 'warn'); }
      });
    }
  };

  // The buttons that only ask the server to do something
  const browseCookiesProfile = () => {
    API.post('/api/browse-folder', {}).then(d => { if (d.path) set('cookies_browser_profile', d.path); });
  };

  // Download Archive File: OPEN FOLDER opens the download folder typed here
  const openArchiveFolder = () => {
    const dir = local.output_dir;
    if (dir) API.post('/api/open-folder', { path: dir }).catch(() => {});
    else showNotif(t('config.toast.noFolder'), t('config.toast.noFolderText'), 'info');
  };

  const openLog = () => {
    API.post('/api/open-log', {})
      .catch(e => e.status === 404
        ? showNotif(t('config.toast.noLog'), e.message, 'info')
        : showNotif(t('common.error'), e.message, 'error'));
  };

  const downloadBackup = () => {
    download('/api/backup').catch(e => showNotif(t('config.toast.backupFailed'), e.message, 'error'));
  };

  // A page in the browser: 'repo' (GitHub), 'nodejs', or none (the latest release)
  const openReleasePage = page => {
    API.post('/api/open-release', page ? { page } : {}).catch(() => {});
  };

  const updateYtdlp = () => {
    setUpdating(true);
    API.post('/api/update-ytdlp', {})
      .then(() => showNotif(t('config.toast.updating'), t('config.toast.updatingText')))
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setUpdating(false));
  };

  return {
    ...props,
    // the form: what's on screen (saved by SAVE CONFIG →), and one setting changed
    local, set, handleSave, handleReset,
    // STORAGE
    browseFolder, namePreview, openArchiveFolder,
    // BEHAVIOR
    setDesktopNotifications,
    // AUTH (cookies)
    browseCookiesProfile, browseCookies, testCookies, testingCookies,
    // DATABASE / backup
    vacuuming, doVacuum, openLog, downloadBackup, restoreInputRef, restoring, handleRestoreFile,
    // versions: MellowDLP, yt-dlp, the GitHub / Node.js pages
    appUpdate, checkingApp, checkAppUpdate, updateInfo, checking, checkUpdate, updating, updateYtdlp, openReleasePage,
    // APPEARANCE
    currentTheme, pickTheme, currentLanguage, systemLanguage, languages: LANGUAGES, pickLanguage,
    // DANGER ZONE
    dangerModal, setDangerModal, doPurge,
  };
}
