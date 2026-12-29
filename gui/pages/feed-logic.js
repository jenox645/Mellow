// The Feed's logic: its state, effects, API calls and handlers, shared by every theme.
// useFeedPage(props) takes what the App hands the Feed and returns everything a view
// draws and every handler it calls (the view itself never calls the API).
'use strict';

import { API, cancelShownDownload } from '../lib/api.js';
import { openFile, openFolder, pickFile, pickFolder } from '../lib/files.js';
import { estimateDownloadBytes, idxRanges, isLinkLike, savedQuality, videoInPlaylist } from '../lib/util.js';
import { defaultToggles, togglesFrom } from '../lib/formats.js';
import { hasSession, useSessionState } from '../lib/hooks.js';
import { ANALYZE_SLOW_MS } from '../lib/constants.js';
import { t } from '../lib/i18n.js';

// The ticked items of a pending list, with what the list shows of each
const listed = items => items.filter(i => i.selected !== false)
  .map(({ idx, id, url, title, thumbnail, uploader, duration }) => ({ idx, id, url, title, thumbnail, uploader, duration }));

export function useFeedPage(props) {
  const { dlState, endedJobs, sysInfo, showNotif, config, setConfig, suggestedUrl, onSuggestedConsumed, onPlaylistDownload, playlistItems, setPlaylistItems, setPlaylistJobId, listIsTold, errorActions } = props;
  // The items of the list analyzed here: a sync's or another download's may be shown in their place
  const ownItems = listIsTold ? null : playlistItems;
  // Kept in sessionStorage: the Feed comes back as it was after switching pages
  const [url, setUrl] = useSessionState('feed_url', '');
  const [analyzing, setAnalyzing] = React.useState(false);
  // Analyze normally takes a few seconds; past ANALYZE_SLOW_MS say why it may hang
  const [analyzeSlow, setAnalyzeSlow] = React.useState(false);
  React.useEffect(() => {
    if (!analyzing) { setAnalyzeSlow(false); return undefined; }
    const timer = setTimeout(() => setAnalyzeSlow(true), ANALYZE_SLOW_MS);
    return () => clearTimeout(timer);
  }, [analyzing]);
  const [fetchingItems, setFetchingItems] = React.useState(false);
  const [info, setInfo] = useSessionState('feed_info', null);
  // Words instead of a link: a YouTube search ({query, items}); kept while
  // results are analyzed one by one
  const [searchResults, setSearchResults] = useSessionState('feed_search', null);
  const [optsOpen, setOptsOpen] = React.useState(false);
  const [advOpen, setAdvOpen] = React.useState(false);
  // Chapter picker: indexes of the chosen chapters of the analyzed video
  const [chaptersOpen, setChaptersOpen] = React.useState(false);
  const [chapterSel, setChapterSel] = React.useState(() => new Set());
  const videoChapters = (info && !info.is_playlist && info.chapters) || [];
  const chosenChapters = videoChapters.filter(c => chapterSel.has(c.index));
  const [mode, setMode] = useSessionState('feed_mode', 'video');
  const [quality, setQuality] = useSessionState('feed_quality', '1080p');
  const [container, setContainer] = useSessionState('feed_container', 'mp4');
  const [audioFmt, setAudioFmt] = useSessionState('feed_audioFmt', 'mp3');
  const [audioQuality, setAudioQuality] = useSessionState('feed_audioQuality', 'best');
  // The on/off options (FORMAT_TOGGLES) as one {key: bool}
  const [toggles, setToggles] = useSessionState('feed_toggles', defaultToggles());
  const setToggle = (key, value) => setToggles(prev => ({ ...prev, [key]: value }));
  const [startTime, setStartTime] = useSessionState('feed_startTime', '');
  const [endTime, setEndTime] = useSessionState('feed_endTime', '');
  const [customFmt, setCustomFmt] = useSessionState('feed_customFmt', '');
  const [downloadPath, setDownloadPath] = useSessionState('feed_downloadPath', '');
  // FILE NAME: this video's own file name (null = the one Config's template gives),
  // kept with the video it was typed for: another analysis starts from its own
  const [fileNameFor, setFileNameFor] = useSessionState('feed_fileName', { url: '', name: null });
  const fileName = info && fileNameFor.url === info.webpage_url ? fileNameFor.name : null;
  const setFileName = name => setFileNameFor({ url: info && info.webpage_url, name });
  // Sent only when it differs from the default (empty = the default)
  const customFileName = info && !info.is_playlist && fileName && fileName.trim() !== (info.file_name || '')
    ? fileName.trim() : '';
  const fileExt = mode === 'audio' ? (audioFmt === 'aac' ? 'm4a' : audioFmt) : container;

  // Each analysis or search is one run; its answer counts only while it is the
  // latest run and the link box still holds what it was started for. Editing
  // the link, STOP and a new analysis drop the one in flight: a late answer would
  // otherwise show another video than the link DOWNLOAD sends (and its file
  // name and chapters with it). The server stops reading a dropped run too: each
  // run has an id its requests carry, and /api/analyze/cancel names it (#147)
  const analyzeRun = React.useRef({ target: null });
  const dropRun = () => {
    const old = analyzeRun.current;
    if (old.id && old.busy > 0) API.post('/api/analyze/cancel', { analysis_id: old.id }).catch(() => {});
  };
  const stopAnalyze = React.useCallback(() => {
    dropRun();
    analyzeRun.current = { target: null };
    setAnalyzing(false);
    setFetchingItems(false);
  }, []);

  const prevUrl = React.useRef(url);
  // The analysis the effect below let go of: React draws it gone a moment later (the
  // effect's update isn't urgent), and an ENTER in between must not take it for the
  // new link's (handleUrlKeyDown)
  const droppedInfo = React.useRef(null);
  React.useEffect(() => {
    if (prevUrl.current !== url) {
      prevUrl.current = url;
      if (url.trim() !== analyzeRun.current.target) stopAnalyze();
      droppedInfo.current = info;
      setInfo(null);
      setPlaylistItems && setPlaylistItems(null);
      setImportedUrls(null);
      setImportedFileName('');
    }
  }, [url, setPlaylistItems]);

  const [vaultLinkPrompt, setVaultLinkPrompt] = React.useState(false);
  const [feedQTab, setFeedQTab] = React.useState('pending');
  const [importedUrls, setImportedUrls] = React.useState(null);
  const [importedFileName, setImportedFileName] = React.useState('');

  // Ref to always call the latest startDownload (avoids stale closure in handleDownload)
  const startDownloadRef = React.useRef(null);

  const isDownloading = dlState && dlState.status !== 'complete' && dlState.status !== 'error';

  // Between POST /api/download and the first 'starting' SSE event isDownloading
  // is still false — block the window so rapid clicks can't enqueue duplicates
  const [submitting, setSubmitting] = React.useState(false);
  // ⏾ LATER: the next download waits for the Config start time
  const [scheduleLater, setScheduleLater] = React.useState(false);
  const scheduleStart = config.schedule_start || '02:00';
  // A list (playlist, picked results, imported links) was queued: the unticked
  // items leave the pending list, and ✕ skips in that job from now on
  const onListQueued = React.useCallback((d) => {
    if (listIsTold) return;     // the list shown is another job's
    setPlaylistItems && setPlaylistItems(prev => prev && prev.filter(i => i.selected !== false));
    if (d.job_id && setPlaylistJobId) setPlaylistJobId(d.job_id);
  }, [listIsTold, setPlaylistItems, setPlaylistJobId]);

  // The job the last DOWNLOAD queued. A short one can start and end between two batches of
  // progress messages: the panel then goes from idle to idle in one render, dlState doesn't
  // change, and the button stayed on STARTING for good. Its ending frees the button too
  const [queuedJob, setQueuedJob] = React.useState(null);
  React.useEffect(() => {
    if (queuedJob && endedJobs && endedJobs.includes(queuedJob)) setSubmitting(false);
  }, [queuedJob, endedJobs]);

  const onQueued = React.useCallback((d) => {
    if (d.job_id) setQueuedJob(d.job_id);
    if (d.status === 'scheduled') {
      setSubmitting(false);
      setScheduleLater(false);
      showNotif(t('feed.toast.scheduled'), t('feed.toast.scheduledText', { time: scheduleStart }), 'success');
    }
    if (d.disk_warning) showNotif(t('feed.toast.lowDisk'), d.disk_warning, 'warn');
    if (d.recent_output_dirs) setConfig(c => ({ ...c, recent_output_dirs: d.recent_output_dirs }));
  }, [scheduleStart, showNotif, setConfig]);
  React.useEffect(() => { setSubmitting(false); }, [dlState]);

  // explicitUrl lets callers analyze a URL the `url` state hasn't caught up
  // to yet (clipboard suggestion); plain onClick passes an event — ignored.
  // A video opened from a playlist or Mix is analyzed alone, with a link to
  // the whole list (wholePlaylist: true analyzes the link as it is).
  const handleAnalyze = React.useCallback((explicitUrl, wholePlaylist = false) => {
    let target = (typeof explicitUrl === 'string' ? explicitUrl : url).trim();
    if (!target) return;
    const run = { target, id: Date.now().toString(36) + Math.random().toString(36).slice(2, 10), busy: 0 };
    const current = () => analyzeRun.current === run;
    const done = () => { if (current()) setAnalyzing(false); };
    // One of this run's requests; `busy` counts those the server is still answering
    const ask = (path, body) => {
      run.busy += 1;
      return API.post(path, { ...body, analysis_id: run.id }).finally(() => { run.busy -= 1; });
    };
    dropRun();
    if (!isLinkLike(target)) {
      analyzeRun.current = run;
      setAnalyzing(true);
      setInfo(null);
      setPlaylistItems && setPlaylistItems(null);
      ask('/api/search', { query: target })
        .then(d => {
          if (!current()) return;
          setSearchResults({ query: d.query, items: d.items || [] });
          if (!(d.items || []).length) showNotif(t('feed.toast.noResults'), t('feed.toast.nothingFound', { query: d.query }), 'warn');
        })
        .catch(e => {
          if (!current()) return;
          const d = e.data || {};
          showNotif(d.title || t('feed.toast.searchFailed'), d.hint || e.message, 'error', errorActions && errorActions(d.action));
        })
        .finally(done);
      return;
    }
    const inList = !wholePlaylist && videoInPlaylist(target);
    if (inList) {
      target = inList.video;
      run.target = target;
      setUrl(target);   // what DOWNLOAD sends
    }
    analyzeRun.current = run;
    setAnalyzing(true);
    setInfo(null);
    setPlaylistItems && setPlaylistItems(null);
    setPlaylistJobId && setPlaylistJobId(null);   // a new list: nothing of it is queued yet
    ask('/api/info', { url: target })
      .then(data => {
        if (!current()) return;
        setInfo(inList && !data.is_playlist ? { ...data, from_list: { url: inList.playlist, mix: inList.mix } } : data);
        if (data.is_playlist && data.items && setPlaylistItems) {
          setPlaylistItems(data.items.map(item => ({ ...item, selected: true })));
          setPlaylistJobId && setPlaylistJobId(null);   // (a running job's list may have come meanwhile)
        } else if (data.is_playlist) {
          setFetchingItems(true);
          ask('/api/playlist-items', { url: target })
            .then(r => {
              if (current() && r.items && setPlaylistItems) {
                setPlaylistItems(r.items.map(item => ({ ...item, selected: true })));
                setPlaylistJobId && setPlaylistJobId(null);
              }
            })
            .catch(() => {})
            .finally(() => { if (current()) setFetchingItems(false); });
        }
      })
      .catch(e => {
        if (!current()) return;
        // Explained when the backend recognises it; the raw text otherwise
        const d = e.data || {};
        showNotif(d.title || t('common.error'), d.hint || e.message, 'error', errorActions && errorActions(d.action));
      })
      .finally(done);
  }, [url, showNotif, setPlaylistItems, errorActions]);

  // Clipboard watcher accepted: load the detected URL and analyze right away
  React.useEffect(() => {
    if (!suggestedUrl || !suggestedUrl.url) return;
    setUrl(suggestedUrl.url);
    handleAnalyze(suggestedUrl.url);
    onSuggestedConsumed && onSuggestedConsumed();
    // handleAnalyze/onSuggestedConsumed intentionally omitted: run only on a new suggestion
  }, [suggestedUrl]);

  // Apply Config-page download defaults when no session state exists yet
  const sessionHadRef = React.useRef({
    mode: hasSession('feed_mode'), quality: hasSession('feed_quality'),
    container: hasSession('feed_container'), audioFmt: hasSession('feed_audioFmt'),
    audioQuality: hasSession('feed_audioQuality'),
  });
  React.useEffect(() => {
    const had = sessionHadRef.current;
    if (!had.mode && config.default_mode) setMode(config.default_mode);
    if (!had.quality && config.default_quality) setQuality(config.default_quality);
    if (!had.container && config.default_container) setContainer(config.default_container);
    if (!had.audioFmt && config.default_audio_format) setAudioFmt(config.default_audio_format);
    if (!had.audioQuality && config.default_audio_quality) setAudioQuality(config.default_audio_quality);
  }, [config.default_mode, config.default_quality, config.default_container, config.default_audio_format, config.default_audio_quality]);

  // ── Format presets — named option bundles stored in config ────────────────
  const [savingPreset, setSavingPreset] = React.useState(false);
  const [presetName, setPresetName] = React.useState('');

  const currentOpts = () => ({
    mode, quality, container, audio_format: audioFmt, audio_quality: audioQuality, ...toggles,
  });

  const applyPreset = (p) => {
    const o = p.opts || {};
    if (o.mode) setMode(o.mode);
    if (o.quality) setQuality(o.quality);
    if (o.container) setContainer(o.container);
    if (o.audio_format) setAudioFmt(o.audio_format);
    if (o.audio_quality) setAudioQuality(o.audio_quality);
    setToggles(togglesFrom(o));
    showNotif(t('feed.toast.presetApplied'), p.name, 'success');
  };

  const persistPresets = (presets) => {
    API.post('/api/config', { download_presets: presets })
      .then(() => setConfig && setConfig(c => ({ ...c, download_presets: presets })))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  const savePreset = () => {
    const name = presetName.trim();
    if (!name) return;
    const presets = (config.download_presets || []).filter(p => p.name !== name)
      .concat([{ name, opts: currentOpts() }]);
    persistPresets(presets);
    setSavingPreset(false);
    setPresetName('');
    showNotif(t('feed.toast.presetSaved'), name, 'success');
  };

  const deletePreset = (name) => {
    persistPresets((config.download_presets || []).filter(p => p.name !== name));
  };

  const handleImportFile = React.useCallback(() => {
    pickFile('.txt')
      .then(path => {
        if (!path) return;
        API.post('/api/read-url-file', { path })
          .then(r => {
            const urls = r.urls || [];
            const fname = path.split(/[\\/]/).pop();
            const isArchive = r.format === 'archive';
            if (!urls.length) {
              showNotif(t('feed.toast.noUrls'), t('feed.toast.noUrlsText', { file: fname }), 'error');
              return;
            }
            if (urls.length === 1) {
              setUrl(urls[0]);
              setImportedUrls(null);
              setImportedFileName('');
              if (isArchive) showNotif(t('feed.toast.archiveImported'), t('feed.toast.oneUrlFrom', { file: fname }), 'success');
            } else {
              setImportedUrls(urls);
              setImportedFileName(fname);
              const fakeItems = urls.map((u, i) => ({ idx: i + 1, title: u, url: u, selected: true }));
              setPlaylistItems && setPlaylistItems(fakeItems);
              setPlaylistJobId && setPlaylistJobId(null);
              setInfo({ is_playlist: true, is_imported: true, title: fname, playlist_count: urls.length });
              showNotif(t('feed.toast.imported'), t('feed.toast.importedText', {
                count: urls.length, file: fname, archive: isArchive ? t('feed.toast.archiveFormat') : '' }), 'success');
            }
          })
          .catch(e => showNotif(t('common.error'), e.message, 'error'));
      })
      .catch(() => {});
  }, [showNotif, setPlaylistItems]);

  // Several search results ticked: they become a list like imported links
  // (DOWNLOAD takes the ticked ones with the options below)
  const pickMany = React.useCallback((items) => {
    const query = (searchResults && searchResults.query) || '';
    setImportedUrls(items.map(i => i.url));
    setImportedFileName('"' + query + '"');
    setPlaylistItems && setPlaylistItems(items.map((it, n) => ({ ...it, idx: n + 1, selected: true })));
    setPlaylistJobId && setPlaylistJobId(null);
    setInfo({ is_playlist: true, is_imported: true, title: t('feed.toast.pickedFrom', { count: items.length, query }),
      playlist_count: items.length, thumbnail: items[0] && items[0].thumbnail });
  }, [searchResults, setPlaylistItems, setPlaylistJobId]);

  const startImportDownload = React.useCallback(() => {
    if (!importedUrls || !importedUrls.length) return;
    // Links removed from the pending list with ✕ stay out
    const urls = ownItems
      ? importedUrls.filter(u => ownItems.some(i => i.url === u && i.selected !== false))
      : importedUrls;
    if (!urls.length) {
      showNotif(t('feed.toast.nothing'), t('feed.toast.noLinksLeft'), 'warn');
      return;
    }
    if (onPlaylistDownload) onPlaylistDownload(urls.length, importedFileName || t('feed.toast.importedList'));
    setSubmitting(true);
    API.post('/api/download', {
      url: urls[0],
      multi_urls: urls,
      ...(ownItems ? { items: listed(ownItems) } : {}),
      mode,
      quality,
      container,
      audio_format: audioFmt,
      audio_quality: audioQuality,
      ...toggles,
      scheduled: scheduleLater,
      ...(downloadPath ? { output_dir: downloadPath } : {}),
    }).then(d => { onQueued(d); onListQueued(d); })
      .catch(e => { showNotif(t('common.error'), e.message, 'error'); setSubmitting(false); });
  }, [importedUrls, ownItems, importedFileName, mode, quality, container, audioFmt, audioQuality, toggles, downloadPath, onPlaylistDownload, showNotif, scheduleLater, onQueued, onListQueued]);

  // Ref so handleDownload/handleUrlKeyDown can call latest startImportDownload without stale closure
  const startImportDownloadRef = React.useRef(null);
  startImportDownloadRef.current = startImportDownload;

  // handleDownload uses a ref so it always calls the latest startDownload without stale closure
  const handleDownload = React.useCallback(() => {
    if (!url.trim() && !importedUrls) return;
    if (info && info.is_imported && importedUrls) {
      startImportDownloadRef.current && startImportDownloadRef.current();
      return;
    }
    if (info && info.is_playlist) {
      if (onPlaylistDownload) onPlaylistDownload(info.playlist_count || 0, info.title || '');
      setVaultLinkPrompt(true);
      return;
    }
    if (startDownloadRef.current) startDownloadRef.current();
  }, [url, info, importedUrls, onPlaylistDownload]);

  const browseDownloadPath = React.useCallback(() => {
    pickFolder(downloadPath || '').then(path => { if (path) setDownloadPath(path); });
  }, [downloadPath]);

  const startDownload = React.useCallback((extra) => {
    setSubmitting(true);
    let ticked = undefined;     // when some are left out: their positions, and which items those are
    let items = undefined;      // what will come: a window opened meanwhile lists it
    if (ownItems && info && info.is_playlist) {
      // Items removed with ✕ are gone from the list: compare with the whole playlist
      const selected = ownItems.filter(i => i.selected !== false);
      const whole = Math.max(info.playlist_count || 0, ...ownItems.map(i => i.idx));
      if (selected.length === 0) {
        showNotif(t('feed.toast.nothing'), t('feed.toast.noItemsLeft'), 'warn');
        setSubmitting(false);
        return;
      }
      items = listed(selected);
      if (selected.length < whole) ticked = { playlist_items: idxRanges(selected.map(i => i.idx)),
        picked: selected.map(({ idx, id, url: link, title }) => ({ idx, id, url: link, title })) };
    }
    API.post('/api/download', {
      url: url.trim(),
      mode,
      quality,
      container,
      audio_format: audioFmt,
      audio_quality: audioQuality,
      ...toggles,
      start_time: startTime,
      end_time: endTime,
      custom_format: customFmt,
      ...(downloadPath ? { output_dir: downloadPath } : {}),
      ...ticked,
      ...(items ? { items } : {}),
      // What the link turned out to be: its text alone doesn't tell (a SoundCloud set, a channel)
      ...(info ? { is_playlist: !!info.is_playlist } : {}),
      ...(chosenChapters.length ? { chapters: chosenChapters } : {}),
      ...(customFileName ? { file_name: customFileName } : {}),
      scheduled: scheduleLater,
      ...extra,
    }).then(d => { onQueued(d); if (info && info.is_playlist) onListQueued(d); })
      .catch(e => { showNotif(t('common.error'), e.message, 'error'); setSubmitting(false); });
  }, [url, mode, quality, container, audioFmt, audioQuality, toggles, startTime, endTime, customFmt, downloadPath, ownItems, info, showNotif, scheduleLater, onQueued, onListQueued, chosenChapters, customFileName]);

  // Keep ref in sync with latest startDownload (assigned during render, safe to read in callbacks)
  startDownloadRef.current = startDownload;

  const handleCancel = React.useCallback(() => {
    cancelShownDownload(dlState).catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [dlState, showNotif]);

  const estimatedBytes = info && !info.is_playlist
    ? estimateDownloadBytes(info, { mode, quality, audioFmt, audioQuality, startTime, endTime, chapters: chosenChapters })
    : null;
  // What the file will be, not only what was picked (a video's best may be lower)
  const { label: qualityLabel, note: qualityNote } = savedQuality(info, quality);
  const playlistTotalSecs = info && info.is_playlist && ownItems
    ? ownItems.reduce((s, i) => s + (i.duration || 0), 0) : 0;
  const diskFree = sysInfo && sysInfo.disk_free_bytes;
  const wontFit = !!(estimatedBytes && diskFree && estimatedBytes > diskFree);

  // A new analysis starts with no chapters chosen
  React.useEffect(() => { setChapterSel(new Set()); }, [info && info.webpage_url]);

  const handlePaste = React.useCallback(() => {
    API.get('/api/clipboard').then(d => {
      if (d.text) setUrl(d.text);
    }).catch(() => {});
  }, []);

  const handleUrlKeyDown = React.useCallback((e) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    // Busy only with an analysis of the link in the box, and the analysis shown is the
    // box's: Enter in the same moment as an edit of the link (the old analysis not yet
    // let go of, or not yet drawn gone) analyzes the new one, never downloads it
    const analyzingThis = analyzing && analyzeRun.current.target === url.trim();
    const shown = info !== droppedInfo.current ? info : null;
    if (!url.trim()) {
      API.get('/api/clipboard').then(d => { if (d.text) setUrl(d.text); }).catch(() => {});
    } else if (!shown && !analyzingThis) {
      handleAnalyze();
    } else if (shown && !isDownloading) {
      if (shown.is_imported && importedUrls) {
        startImportDownloadRef.current && startImportDownloadRef.current();
      } else {
        handleDownload();
      }
    }
  }, [url, info, analyzing, isDownloading, importedUrls, handleAnalyze, handleDownload]);

  const pipelineStage = dlState
    ? dlState.status === 'processing' ? 'processing' : 'downloading'
    : 'done';
  // What the view's own links and buttons do (Classic had these inline)
  const toggleChapter = React.useCallback((index) => setChapterSel(prev => {
    const next = new Set(prev);
    if (next.has(index)) next.delete(index); else next.add(index);
    return next;
  }), []);
  const chooseAllChapters = React.useCallback(() => setChapterSel(new Set(videoChapters.map(c => c.index))), [videoChapters]);
  const chooseNoChapters = React.useCallback(() => setChapterSel(new Set()), []);
  const cancelPreset = React.useCallback(() => { setSavingPreset(false); setPresetName(''); }, []);
  const openPreviousDownload = React.useCallback(() => {
    openFile(info.previous_download.file_path);
  }, [info]);
  const showPreviousDownload = React.useCallback(() => {
    openFolder(info.previous_download.file_path);
  }, [info]);
  // A video opened from a playlist or Mix: analyze the whole list instead
  const analyzeWholeList = React.useCallback(() => {
    setUrl(info.from_list.url);
    handleAnalyze(info.from_list.url, true);
  }, [info, handleAnalyze]);
  const pickSearchResult = React.useCallback((item) => {
    setUrl(item.url);
    handleAnalyze(item.url);
  }, [handleAnalyze]);
  const clearSearch = React.useCallback(() => setSearchResults(null), []);
  // ↻ next to the queue: read the playlist's items again
  const refreshPlaylistItems = React.useCallback(() => {
    if (!url.trim()) return;
    API.post('/api/playlist-items', { url: url.trim() })
      .then(r => {
        if (r.items && setPlaylistItems) {
          setPlaylistItems(r.items.map(i => ({ ...i, selected: true })));
          setPlaylistJobId && setPlaylistJobId(null);
        }
      })
      .catch(() => {});
  }, [url, setPlaylistItems, setPlaylistJobId]);
  // The vault-link prompt shown for a playlist's DOWNLOAD
  const closeVaultLinkPrompt = React.useCallback(() => setVaultLinkPrompt(false), []);
  const promptJustDownload = React.useCallback(() => {
    setVaultLinkPrompt(false);
    if (startDownloadRef.current) startDownloadRef.current();
  }, []);
  const promptLinkAndDownload = React.useCallback((extra) => {
    setVaultLinkPrompt(false);
    if (startDownloadRef.current) startDownloadRef.current(extra);
  }, []);

  return {
    ...props,
    // the link box
    url, setUrl, handleUrlKeyDown, handleAnalyze, stopAnalyze, analyzing, analyzeSlow, handlePaste, handleImportFile,
    importedUrls, importedFileName,
    // SAVE TO
    downloadPath, setDownloadPath, browseDownloadPath,
    // OPTIONS
    optsOpen, setOptsOpen, advOpen, setAdvOpen,
    mode, setMode, quality, setQuality, container, setContainer, audioFmt, setAudioFmt, audioQuality, setAudioQuality,
    toggles, setToggle, startTime, setStartTime, endTime, setEndTime, customFmt, setCustomFmt,
    savingPreset, setSavingPreset, presetName, setPresetName, savePreset, cancelPreset, applyPreset, deletePreset,
    currentOpts,
    videoChapters, chaptersOpen, setChaptersOpen, chapterSel, chosenChapters, toggleChapter, chooseAllChapters,
    chooseNoChapters,
    // the analyzed link
    info, fetchingItems, fileName, setFileName, fileExt, estimatedBytes, wontFit, diskFree, playlistTotalSecs,
    qualityLabel, qualityNote,
    itemCount: ownItems ? ownItems.length : info ? info.playlist_count : 0,
    openPreviousDownload, showPreviousDownload, analyzeWholeList, refreshPlaylistItems,
    // DOWNLOAD / ⏾ LATER / progress
    handleDownload, submitting, isDownloading, scheduleLater, setScheduleLater, scheduleStart, handleCancel,
    pipelineStage,
    // search results
    searchResults, pickSearchResult, pickMany, clearSearch,
    // the queue preview
    feedQTab, setFeedQTab,
    // the vault-link prompt (playlists)
    vaultLinkPrompt, closeVaultLinkPrompt, promptJustDownload, promptLinkAndDownload,
  };
}
