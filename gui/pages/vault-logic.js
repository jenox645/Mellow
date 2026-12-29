// The Vault's logic: its state, effects, API calls and handlers, shared by every theme.
// useVaultPage(props) takes what the App hands the Vault and returns everything a view
// draws (the folder cards and, once one is open, its files) and every handler it calls;
// the view itself never calls the API.
'use strict';

import { API } from '../lib/api.js';
import { openFile, openFolder, pickFolder } from '../lib/files.js';
import { fmtBytes } from '../lib/util.js';
import {
  MOSAIC_PRELOAD_MARGIN, TAGGABLE_AUDIO, VIDEO_EXTS, PROGRESSIVE_FILES_FIRST, PROGRESSIVE_FILES_CHUNK,
  PROGRESSIVE_FOLDERS_FIRST, PROGRESSIVE_FOLDERS_CHUNK,
} from '../lib/constants.js';
import { useProgressiveBlocks, useProgressiveList } from '../lib/hooks.js';
import { useFitInWindow } from '../components/common.jsx';
import { useMarquee } from '../components/marquee.jsx';
import { clickSelect } from '../lib/selection.js';
import { onLanguageChange, t } from '../lib/i18n.js';
import { eachInOurWords, inOurWords } from '../lib/server-text.js';

export const BYTES_PER_GB = 1024 ** 3;
const NO_FILES = [];

export const isVideoExt = (ext) => VIDEO_EXTS.includes((ext || '').toLowerCase());
// A folder card marked `missing` (vault.folder_gone): it was there, it isn't now. In the current
// language: every theme's view imports it, and an imported `let` follows each change of it
export let MISSING_HINT = t('vault.card.missingHint');
onLanguageChange(() => { MISSING_HINT = t('vault.card.missingHint'); });
// In-app preview: streams through /api/vault/stream (Range-aware, seekable)
export const mediaStreamUrl = (path) => '/api/vault/stream?path=' + encodeURIComponent(path);

export function useVaultPage(props) {
  const { vaultFolders, selectedFolder, setSelectedFolder, config, setConfig, showNotif, onRefreshVault, isDownloading } = props;
  const [files, setFiles] = React.useState([]);
  const [loading, setLoading] = React.useState(false);
  const [ctxMenu, setCtxMenu] = React.useState(null);
  const [libraryEntries, setLibraryEntries] = React.useState([]);
  const [syncingId, setSyncingId] = React.useState(null);
  const [deleteConfirm, setDeleteConfirm] = React.useState(null);
  const [dragOver, setDragOver] = React.useState(false);
  const [dropModal, setDropModal] = React.useState(null);
  const [vaultSearch, setVaultSearch] = React.useState('');
  const [vaultSort, setVaultSort] = React.useState('name');
  const [folderMosaics, setFolderMosaics] = React.useState({});
  const [cardMenuData, setCardMenuData] = React.useState(null); // { folder, top, right }
  const ctxMenuRef = useFitInWindow(ctxMenu);
  const cardMenuRef = useFitInWindow(cardMenuData);
  const [linkPlModal, setLinkPlModal] = React.useState(null);
  const [renameModal, setRenameModal] = React.useState(null);
  const [moveModal, setMoveModal] = React.useState(null);   // {folder, into, moving}
  const [syncModal, setSyncModal] = React.useState(null);
  const [retagOpen, setRetagOpen] = React.useState(false);
  const [retagging, setRetagging] = React.useState(false);
  const [folderStatsModal, setFolderStatsModal] = React.useState(null); // folder stats modal
  const [folderStatsData, setFolderStatsData] = React.useState(null);
  // path → thumbnail URL for the open folder; null until known, so a card
  // doesn't fetch a guessed URL first and the right one after
  // The open folder's thumbnail URLs, with the folder they were looked up for: shown only for that
  // folder, so a folder opened again (or another one) starts without pictures and gets them once its
  // cards are laid out. Pictures put in with the cards in one go were all loaded at once, lazy or not:
  // 2,000 of them in a big folder (#126)
  const [thumbsFor, setThumbsFor] = React.useState({ folder: null, thumbs: null });
  const [vaultScale, setVaultScale] = React.useState(() => { try { return localStorage.getItem('vault_scale') || 'md'; } catch { return 'md'; } });
  const [selectedFiles, setSelectedFiles] = React.useState(new Set());
  const [selectionMode, setSelectionMode] = React.useState(false);
  const [deleteManyConfirm, setDeleteManyConfirm] = React.useState(false);
  const selectAnchor = React.useRef(null);     // where a Shift-click range starts
  const filesBoxRef = React.useRef(null);
  const marquee = useMarquee(filesBoxRef, selectedFiles, setSelectedFiles);
  // LIST is for an open folder; the folder cards use SM there
  const gridScale = vaultScale === 'list' ? 'sm' : vaultScale;
  const [randomizerCount, setRandomizerCount] = React.useState(5);
  const [randomizedFiles, setRandomizedFiles] = React.useState(null);
  const [watchArchivePrompt, setWatchArchivePrompt] = React.useState(null); // { path }
  const [dupModal, setDupModal] = React.useState(false);
  const [previewFile, setPreviewFile] = React.useState(null);
  const [budgetInput, setBudgetInput] = React.useState('');
  const [cleanupData, setCleanupData] = React.useState(null);

  const budgets = config.vault_budgets || {};

  const handleSetBudget = React.useCallback((folderPath, gb) => {
    const bytes = gb ? Math.round(parseFloat(gb) * BYTES_PER_GB) : null;
    if (gb && (!Number.isFinite(parseFloat(gb)) || parseFloat(gb) <= 0)) {
      showNotif(t('vault.toast.invalidBudget'), t('vault.toast.invalidBudgetText'), 'error');
      return;
    }
    API.post('/api/vault/budget', { path: folderPath, budget_bytes: bytes })
      .then(d => {
        setConfig && setConfig(c => ({ ...c, vault_budgets: d.budgets }));
        const folderName = folderPath.split(/[\\/]/).pop();
        showNotif(bytes ? t('vault.toast.budgetSet') : t('vault.toast.budgetCleared'),
          bytes ? t('vault.toast.budgetFor', { size: fmtBytes(bytes), folder: folderName }) : folderName, 'success');
        setCleanupData(null);
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [setConfig, showNotif]);

  const loadCleanupCandidates = React.useCallback((folderPath) => {
    setCleanupData('loading');
    API.get('/api/vault/cleanup-candidates?path=' + encodeURIComponent(folderPath))
      .then(setCleanupData)
      .catch(e => { showNotif(t('common.error'), e.message, 'error'); setCleanupData(null); });
  }, [showNotif]);

  const refreshLibraryEntries = React.useCallback(() => {
    API.get('/api/library').then(setLibraryEntries).catch(() => {});
  }, []);

  React.useEffect(() => {
    refreshLibraryEntries();
  }, []);

  const loadFolder = React.useCallback((folder) => {
    setLoading(true);
    setThumbsFor({ folder: null, thumbs: null });
    API.get('/api/vault/folder?path=' + encodeURIComponent(folder))
      .then(d => {
        const loaded = d.files || [];
        setFiles(loaded);
        if (!loaded.length) { setThumbsFor({ folder, thumbs: {} }); return; }
        API.post('/api/vault/file-thumbs', { paths: loaded.map(f => f.path) })
          .then(r => setThumbsFor({ folder, thumbs: r.thumbs || {} }))
          .catch(() => setThumbsFor({ folder, thumbs: {} }));
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setLoading(false));
  }, [showNotif]);

  // Reloaded when the folder changes on disk too: a sync (or a move) that
  // finished while it was open refreshes the vault, and its counts with it
  const openFolderMeta = vaultFolders.find(f => f.path === selectedFolder);
  const openFolderStamp = openFolderMeta ? [openFolderMeta.item_count, openFolderMeta.size_bytes, openFolderMeta.modified_at].join('|') : '';
  React.useEffect(() => {
    if (selectedFolder) loadFolder(selectedFolder);
  }, [selectedFolder, loadFolder, openFolderStamp]);

  // A selection belongs to its folder: kept, DELETE in the next folder would
  // remove files of the one before
  React.useEffect(() => {
    setSelectedFiles(new Set());
    selectAnchor.current = null;
  }, [selectedFolder]);

  // A folder card's mosaic is asked for once the card comes near the screen (#126): a vault of 200
  // folders asked for all their pictures at once, and an open folder's own pictures waited behind them.
  // The view puts mosaicRef(path) on each card
  const mosaicAsked = React.useRef(new Set());
  const mosaicObserver = React.useRef(null);
  const mosaicRefs = React.useRef(new Map());
  const loadMosaic = React.useCallback((path) => {
    if (mosaicAsked.current.has(path)) return;
    mosaicAsked.current.add(path);
    API.get('/api/vault/folder-previews?path=' + encodeURIComponent(path))
      .then(d => setFolderMosaics(prev => ({ ...prev, [path]: d.thumbs || [] })))
      .catch(() => setFolderMosaics(prev => ({ ...prev, [path]: [] })));
  }, []);
  const mosaicRef = React.useCallback((path) => {
    if (!mosaicRefs.current.has(path)) {
      mosaicRefs.current.set(path, (el) => {
        if (!el) return;
        if (typeof IntersectionObserver === 'undefined') { loadMosaic(path); return; }
        if (!mosaicObserver.current) {
          mosaicObserver.current = new IntersectionObserver(entries => entries.forEach(entry => {
            if (!entry.isIntersecting) return;
            mosaicObserver.current.unobserve(entry.target);
            loadMosaic(entry.target.dataset.mosaicPath);
          }), { rootMargin: MOSAIC_PRELOAD_MARGIN });
        }
        el.dataset.mosaicPath = path;
        mosaicObserver.current.observe(el);
      });
    }
    return mosaicRefs.current.get(path);
  }, [loadMosaic]);
  React.useEffect(() => () => mosaicObserver.current && mosaicObserver.current.disconnect(), []);

  const selectedFolderMeta = vaultFolders.find(f => f.path === selectedFolder);
  // The server links a folder to its library entry (library_id); matching on
  // the folder name here attached "My Music" to an entry called "Music"
  const libEntry = selectedFolderMeta && selectedFolderMeta.library_id
    ? libraryEntries.find(e => e.id === selectedFolderMeta.library_id)
    : null;

  // Same sync as the folder card: every linked playlist, in the format the
  // folder remembers. (It used to sync only the library entry's first URL,
  // with the entry's settings.) Library sync is the fallback for entries
  // made before playlists were linked to folders.
  const handleSync = React.useCallback(() => {
    if (!selectedFolder) return;
    if (isDownloading) showNotif(t('vault.toast.note'), t('vault.toast.syncAfter'), 'info');
    setSyncingId(selectedFolder);
    const label = libEntry ? libEntry.name : selectedFolder.split(/[\\/]/).pop();
    API.post('/api/vault/sync', { path: selectedFolder })
      .catch(e => {
        if (!libEntry || e.status !== 400) throw e;
        return API.post('/api/library/' + libEntry.id + '/sync', { mode: libEntry.sync_mode || 'add' });
      })
      .then(() => showNotif(t('vault.toast.syncStarted'), label))
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setSyncingId(null));
  }, [selectedFolder, libEntry, isDownloading, showNotif]);

  // The card and this view read different stamps; show whichever is newer
  const lastSynced = [libEntry && libEntry.last_synced, selectedFolderMeta && selectedFolderMeta.last_synced]
    .filter(Boolean)
    .sort((a, b) => new Date(b) - new Date(a))[0] || null;
  // A folder with linked playlists can sync before its first sync, too
  const canSync = !!(libEntry || (selectedFolderMeta && selectedFolderMeta.playlist_count > 0));
  // RE-TAG makes one album of the folder's own files: a subfolder's keep their tags
  const taggableCount = files.filter(f => !f.folder && TAGGABLE_AUDIO.includes((f.ext || '').toLowerCase())).length;

  // RE-TAG: album, track numbers (the linked playlist's current order) and
  // artists for the audio files already here, as a download now writes them
  const handleRetag = React.useCallback(() => {
    if (!selectedFolder) return;
    setRetagging(true);
    API.post('/api/vault/retag', { path: selectedFolder })
      .then(r => {
        setRetagOpen(false);
        const numbered = r.numbered ? t('vault.toast.numbered', { count: r.numbered }) : '';
        showNotif(t('vault.toast.tagsUpdated'), t('vault.toast.tagged', { count: r.tagged, s: r.tagged === 1 ? '' : 's', album: r.album }) + numbered
          + (r.unchanged ? t('vault.toast.unchanged', { count: r.unchanged }) : '')
          + (r.failed ? t('vault.toast.notWritten', { count: r.failed }) : ''),
          r.failed ? 'warn' : 'success');
      })
      .catch(e => showNotif(t('vault.toast.retagFailed'), e.message, 'error'))
      .finally(() => setRetagging(false));
  }, [selectedFolder, showNotif]);

  // ≡ LYRICS: synced lyrics for the songs here without any. The server looks up a few seconds' worth
  // a call; `lyricsRun` is what it is at, null when it isn't running. Pressed again, it stops
  const [lyricsRun, setLyricsRun] = React.useState(null);
  const lyricsStop = React.useRef(false);
  const openFolderRef = React.useRef(selectedFolder);
  openFolderRef.current = selectedFolder;
  const songsWithoutLyrics = files.filter(f => !isVideoExt(f.ext) && !f.lyrics).length;
  React.useEffect(() => () => { lyricsStop.current = true; }, []);
  const handleLyrics = React.useCallback(async () => {
    if (lyricsRun) { lyricsStop.current = true; return; }
    if (!selectedFolder) return;
    lyricsStop.current = false;
    setLyricsRun({ folder: selectedFolder, done: 0, total: 0 });
    let found = 0, missing = 0, after = '', failed = null;
    while (after !== null && !lyricsStop.current && !failed) {
      let r;
      try {
        r = await API.post('/api/vault/lyrics', { path: selectedFolder, after });
      } catch (e) {
        failed = e;
        r = e.data || {};
      }
      found += r.found || 0;
      missing += r.missing || 0;
      after = r.next || null;
      if (!failed) setLyricsRun({ folder: selectedFolder, done: r.done, total: r.total });
    }
    setLyricsRun(null);
    showNotif(failed ? t('vault.toast.lyricsFailed') : t('vault.toast.lyricsDone'),
      (failed ? failed.message + ' · ' : '') + t('vault.toast.lyricsFound', { count: found })
        + (missing ? t('vault.toast.lyricsMissing', { count: missing }) : ''),
      failed ? 'error' : found ? 'success' : 'info');
    // The LRC marks, unless another folder is open by now
    if (found && openFolderRef.current === selectedFolder) loadFolder(selectedFolder);
  }, [lyricsRun, selectedFolder, showNotif, loadFolder]);

  // CHECK LENGTHS: this folder's files that are shorter than their site said. Asked for a few seconds'
  // worth at a time, like the lyrics; pressed again, it stops. `shortFound` opens the dialog
  const [lengthsRun, setLengthsRun] = React.useState(null);
  const [shortFound, setShortFound] = React.useState(null);
  const lengthsStop = React.useRef(false);
  React.useEffect(() => () => { lengthsStop.current = true; }, []);
  const handleLengths = React.useCallback(async () => {
    if (lengthsRun) { lengthsStop.current = true; return; }
    const folder = selectedFolder;
    const stopped = () => lengthsStop.current || openFolderRef.current !== folder;
    lengthsStop.current = false;
    setLengthsRun({ done: 0, total: 0 });
    const short = [];
    let unknown = 0, total = 0, after = '';
    try {
      while (after !== null && !stopped()) {
        const r = await API.post('/api/vault/short-files', { path: folder, after });
        short.push(...r.short);
        unknown += r.unknown;
        total = r.total;
        after = r.next;
        setLengthsRun({ done: r.done, total });
      }
    } catch (e) {
      showNotif(t('vault.toast.lengthsFailed'), e.message, 'error');
      return;
    } finally {
      setLengthsRun(null);
    }
    if (openFolderRef.current !== folder) return;
    if (short.length) setShortFound({ folder, short, unknown, asked: [] });
    else if (after === null) {
      showNotif(t('vault.toast.lengthsWhole'), t('vault.toast.lengthsWholeText', { count: total - unknown })
        + (unknown ? ' · ' + t('vault.short.unknown', { count: unknown }) : ''), 'success');
    }
  }, [lengthsRun, selectedFolder, showNotif]);

  // Download short files again, each next to the one that is there
  const fetchShortFiles = React.useCallback((files) => files.forEach(f => {
    API.post('/api/vault/retry-item', { path: shortFound.folder, url: f.url, again: true })
      .then(() => setShortFound(s => s && { ...s, asked: [...s.asked, f.path] }))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }), [shortFound, showNotif]);

  // The folder as an .m3u8 any player opens, saved inside it
  const handleSavePlaylist = React.useCallback(() => {
    API.post('/api/vault/playlist-file', { path: selectedFolder })
      .then(r => showNotif(t('vault.toast.playlistSaved'),
        t('vault.toast.playlistSavedText', { count: r.count, name: r.path.split(/[\\/]/).pop() }), 'success'))
      .catch(e => showNotif(t('vault.toast.playlistFailed'), e.message, 'error'));
  }, [selectedFolder, showNotif]);

  // What the folder's last sync did; refetched when a sync finishes (lastSynced moves)
  const [syncReport, setSyncReport] = React.useState(null);
  React.useEffect(() => {
    setSyncReport(null);
    if (!selectedFolder) return;
    API.get('/api/vault/sync-report?path=' + encodeURIComponent(selectedFolder))
      .then(d => setSyncReport(d.report && { ...inOurWords(d.report), failed: eachInOurWords(d.report.failed) }))
      .catch(() => {});
  }, [selectedFolder, lastSynced, vaultFolders]);

  const handleRandomize = React.useCallback(() => {
    // The folder listing holds media files only
    if (!files.length) { showNotif(t('vault.toast.noMedia'), t('vault.toast.noMediaText'), 'error'); return; }
    // Fisher–Yates: sort() with a random comparator favours some orders
    const shuffled = [...files];
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    setRandomizedFiles(shuffled.slice(0, Math.min(Number(randomizerCount) || 1, shuffled.length)));
    setSelectedFiles(new Set());
    setSelectionMode(true);
  }, [files, randomizerCount, showNotif]);

  // The open folder's files as shown: searched, then sorted
  const shownFiles = React.useMemo(() => files
    .filter(f => !vaultSearch || ((f.folder || '') + '/' + f.name).toLowerCase().includes(vaultSearch.toLowerCase()))
    .sort((a, b) => {
      if (vaultSort === 'size') return (b.size_bytes || 0) - (a.size_bytes || 0);
      if (vaultSort === 'date') return (b.created || 0) - (a.created || 0);
      return (a.folder || '').localeCompare(b.folder || '') || a.name.localeCompare(b.name);     // each subfolder's together
    }), [files, vaultSearch, vaultSort]);

  // What the view draws: the same lists, a chunk per frame (a folder of 2,000
  // files drawn at once froze the window for half a second). Selecting, Ctrl/⌘+A
  // and PLAY use the whole lists. Nothing while a folder loads: the steps start
  // with its own files, not the last folder's
  const fileBlocks = useProgressiveBlocks(loading ? NO_FILES : shownFiles,
    `${selectedFolder}|${vaultSort}|${vaultSearch}|${vaultScale}`, PROGRESSIVE_FILES_FIRST, PROGRESSIVE_FILES_CHUNK);
  const renderedFolders = useProgressiveList(vaultFolders, 'folders',
    PROGRESSIVE_FOLDERS_FIRST, PROGRESSIVE_FOLDERS_CHUNK);

  // Keys in an open folder, as in a file explorer: Ctrl/⌘+A selects every file
  // shown, Esc clears the selection, Delete asks to delete the selected files
  React.useEffect(() => {
    if (!selectedFolder) return undefined;
    const onKey = (e) => {
      if (e.target.closest && e.target.closest('input, textarea, select, [contenteditable]')) return;
      if (document.querySelector('.modal-box')) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a' && shownFiles.length) {
        e.preventDefault();
        setSelectedFiles(new Set(shownFiles.map(f => f.path)));
      } else if (e.key === 'Escape' && selectedFiles.size) {
        setSelectedFiles(new Set());
      } else if (e.key === 'Delete' && selectedFiles.size) {
        setDeleteManyConfirm(true);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [selectedFolder, shownFiles, selectedFiles]);

  const handlePlayAll = React.useCallback(() => {
    const paths = shownFiles.map(f => f.path);
    if (!paths.length) return;
    API.post('/api/vault/play-files', { paths })
      .then(() => showNotif(t('vault.toast.playing'), t('vault.toast.playingText', { count: paths.length }), 'success'))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [shownFiles, showNotif]);

  const handlePlayRandom = React.useCallback(() => {
    const randPaths = (randomizedFiles || []).map(f => f.path);
    const manualPaths = files.filter(f => selectedFiles.has(f.path)).map(f => f.path);
    const paths = [...new Set([...randPaths, ...manualPaths])];
    if (!paths.length) return;
    API.post('/api/vault/play-files', { paths })
      .then(() => showNotif(t('vault.toast.playing'), t('vault.toast.playingText', { count: paths.length }), 'success'))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [randomizedFiles, selectedFiles, files, showNotif]);

  const handlePlaySelected = React.useCallback(() => {
    if (!selectedFiles.size) return;
    const paths = files.filter(f => selectedFiles.has(f.path)).map(f => f.path);
    API.post('/api/vault/play-files', { paths })
      .then(() => showNotif(t('vault.toast.playing'), t('vault.toast.playingText', { count: paths.length }), 'success'))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [selectedFiles, files, showNotif]);

  const handleDeleteSelected = React.useCallback(() => {
    if (!selectedFiles.size) return;
    const paths = [...selectedFiles];
    Promise.all(paths.map(p => API.del('/api/vault/file', { path: p }).then(() => p, () => null)))
      .then(results => {
        const deleted = new Set(results.filter(Boolean));
        setFiles(f => f.filter(x => !deleted.has(x.path)));
        if (deleted.size) deletedHere.current = true;
        const failed = paths.length - deleted.size;
        if (deleted.size) showNotif(t('vault.toast.deleted'), t('vault.toast.deletedCount', { count: deleted.size }));
        if (failed) showNotif(t('vault.toast.notDeleted'), t('vault.toast.notDeletedText', { count: failed }), 'error');
        setSelectedFiles(new Set());
        setSelectionMode(false);
        setDeleteManyConfirm(false);
      });
  }, [selectedFiles, showNotif]);

  // Files deleted in the open folder: its card counts them again once the folder is left (at once, the
  // open folder would be read again under the reader)
  const deletedHere = React.useRef(false);
  React.useEffect(() => () => {
    if (!deletedHere.current) return;
    deletedHere.current = false;
    onRefreshVault && onRefreshVault();
  }, [selectedFolder, onRefreshVault]);

  const handleOpenFile = React.useCallback((path) => {
    openFile(path);
  }, []);

  const handleOpenFolder = React.useCallback((path) => {
    openFolder(path);
  }, []);

  const handleDeleteFile = React.useCallback((file) => {
    setDeleteConfirm(file);
    setCtxMenu(null);
  }, []);

  const confirmDelete = React.useCallback(() => {
    if (!deleteConfirm) return;
    API.del('/api/vault/file', { path: deleteConfirm.path })
      .then(() => {
        setFiles(f => f.filter(x => x.path !== deleteConfirm.path));
        setSelectedFiles(sel => new Set([...sel].filter(path => path !== deleteConfirm.path)));
        showNotif(t('vault.toast.deleted'), deleteConfirm.name);
        // One of a folder's cleanup candidates: the next ones, and its card's new size
        if (folderStatsModal) { loadCleanupCandidates(folderStatsModal.path); onRefreshVault && onRefreshVault(); }
        else deletedHere.current = true;
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setDeleteConfirm(null));
  }, [deleteConfirm, showNotif, folderStatsModal, loadCleanupCandidates, onRefreshVault]);

  React.useEffect(() => {
    const close = () => { setCtxMenu(null); setCardMenuData(null); };
    document.addEventListener('click', close);
    return () => document.removeEventListener('click', close);
  }, []);

  const handleVaultRemove = React.useCallback((folder) => {
    API.post('/api/vault/remove', { path: folder.path })
      .then(() => {
        showNotif(t('vault.toast.removed'), folder.name);
        if (selectedFolder === folder.path) setSelectedFolder(null);
        setFolderMosaics(prev => { const next = { ...prev }; delete next[folder.path]; return next; });
        onRefreshVault && onRefreshVault();
        refreshLibraryEntries();
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
    setCardMenuData(null);
  }, [showNotif, onRefreshVault, selectedFolder, setSelectedFolder, refreshLibraryEntries]);

  const handleVaultRename = React.useCallback((folder, name) => {
    API.post('/api/vault/rename', { path: folder.path, name })
      .then(() => {
        setFolderMosaics(prev => { const next = { ...prev }; delete next[folder.path]; return next; });
        onRefreshVault && onRefreshVault();
        refreshLibraryEntries();
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
    setRenameModal(null);
  }, [showNotif, onRefreshVault, refreshLibraryEntries]);

  // Move a folder elsewhere (the wrong one was picked): choose where, then confirm
  const pickMoveTarget = React.useCallback((folder) => {
    setCardMenuData(null);
    const parent = folder.path.replace(/[\\/][^\\/]+[\\/]?$/, '');
    pickFolder(parent).then(path => { if (path) setMoveModal({ folder, into: path }); });
  }, []);

  const handleMove = React.useCallback(() => {
    const { folder, into } = moveModal;
    setMoveModal(m => ({ ...m, moving: true }));
    API.post('/api/vault/move', { path: folder.path, into })
      .then(d => {
        showNotif(t('vault.toast.moved'), folder.name + ' → ' + d.path, 'success');
        setFolderMosaics(prev => { const next = { ...prev }; delete next[folder.path]; return next; });
        if (selectedFolder === folder.path) setSelectedFolder(d.path);
        onRefreshVault && onRefreshVault();
        refreshLibraryEntries();
        setMoveModal(null);
      })
      .catch(e => { showNotif(t('vault.toast.notMoved'), e.message, 'error'); setMoveModal(m => m && { ...m, moving: false }); });
  }, [moveModal, showNotif, selectedFolder, setSelectedFolder, onRefreshVault, refreshLibraryEntries]);


  const handleWatchFolder = React.useCallback(() => {
    pickFolder().then(path => { if (path) setWatchArchivePrompt({ path }); });
  }, []);

  const confirmWatchFolder = React.useCallback((folderPath, createArchive) => {
    setWatchArchivePrompt(null);
    API.post('/api/vault/watch', { path: folderPath, create_archive: createArchive })
      .then(() => {
        showNotif(t('vault.toast.watchAdded'), folderPath.split(/[\\/]/).pop() + (createArchive ? t('vault.toast.archiveCreated') : ''), 'success');
        onRefreshVault && onRefreshVault();
      })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [showNotif, onRefreshVault]);

  const handleDragOver = (e) => { e.preventDefault(); e.stopPropagation(); setDragOver(true); };
  const handleDragLeave = (e) => { e.preventDefault(); setDragOver(false); };
  const handleDrop = (e) => {
    e.preventDefault(); e.stopPropagation(); setDragOver(false);
    const droppedFiles = Array.from(e.dataTransfer.files || []);
    if (droppedFiles.length > 0) {
      const first = droppedFiles[0];
      setDropModal({ name: first.name });
    }
  };

  // A file's thumbnail: the one the folder listing found, the server's frame grab otherwise
  const fileThumbs = selectedFolder && thumbsFor.folder === selectedFolder ? thumbsFor.thumbs : null;
  React.useEffect(() => {
    if (selectedFolder) return;
    setThumbsFor({ folder: null, thumbs: null });
    setFiles([]);
  }, [selectedFolder]);
  // The file's version in the URL: a changed file is a new picture, never the one the window kept
  const fileThumbUrl = (file) => fileThumbs[file.path]
    || '/api/vault/thumb?path=' + encodeURIComponent(file.path) + '&v=' + Math.round((file.modified || 0) * 1e3);

  // A click opens the file; with SELECT on, Ctrl/⌘ or Shift it selects instead
  // (Shift: the range from the last file clicked), like a file explorer
  const onFileClick = (e, file) => {
    if (marquee.consumeClick()) return;
    const add = e.ctrlKey || e.metaKey;
    if (!(selectionMode || add || e.shiftKey)) { handleOpenFile(file.path); return; }
    const r = clickSelect(selectedFiles, shownFiles.map(f => f.path), file.path,
      { add: add || selectionMode, shift: e.shiftKey }, selectAnchor.current);
    selectAnchor.current = r.anchor;
    setSelectedFiles(r.selected);
  };
  const showChecks = selectionMode || selectedFiles.size > 0;
  const folderName = selectedFolder ? selectedFolder.split(/[\\/]/).pop() : '';

  // SM / MD / LG / ☰ LIST, remembered in this browser
  const setScale = React.useCallback((s) => {
    setVaultScale(s);
    try { localStorage.setItem('vault_scale', s); } catch { /* storage blocked: this session only */ }
  }, []);

  const refreshAll = React.useCallback(() => {
    onRefreshVault && onRefreshVault();
    refreshLibraryEntries();
  }, [onRefreshVault, refreshLibraryEntries]);

  const syncAll = React.useCallback(() => {
    API.post('/api/vault/sync-all', {})
      .then(d => {
        // A folder whose drive is unplugged waits until it's back (vault.folder_gone)
        const missing = (d.missing || []).length;
        if (!missing) showNotif(t('vault.toast.syncAllQueued'), t('vault.toast.foldersQueued', { count: d.count }), 'success');
        else showNotif(d.count ? t('vault.toast.syncAllQueued') : t('vault.toast.nothingSynced'),
          (d.count ? t('vault.toast.foldersQueuedThen', { count: d.count }) : '') + t('vault.toast.notFound', { count: missing }),
          d.count ? 'info' : 'error');
      })
      .catch(e => showNotif(t('vault.toast.syncError'), e.message, 'error'));
  }, [showNotif]);

  // Stats & Budget of a folder card: the dialog opens, its numbers follow
  const openFolderStats = React.useCallback((f) => {
    setCardMenuData(null);
    setFolderStatsData(null);
    setCleanupData(null);
    setBudgetInput(budgets[f.path] ? String(budgets[f.path] / BYTES_PER_GB) : '');
    setFolderStatsModal(f);
    API.get('/api/vault/folder-stats?path=' + encodeURIComponent(f.path)).then(setFolderStatsData).catch(() => {});
  }, [budgets]);

  const generateArchive = React.useCallback((f) => {
    setCardMenuData(null);
    API.post('/api/vault/archive-generate', { path: f.path })
      .then(d => showNotif(t('vault.toast.archiveReady'), d.migrated ? t('vault.toast.archiveMigrated') : t('vault.toast.archiveIn', { folder: f.name }), 'success'))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [showNotif]);

  // One of the cleanup candidates (oldest files of a folder over its budget)
  // asks first, as every other delete does
  const deleteCleanupCandidate = setDeleteConfirm;

  // A failed item of the last sync, into this folder in the format it syncs with
  const retrySyncItem = React.useCallback((url) => API.post('/api/vault/retry-item', { path: selectedFolder, url })
    .then(() => showNotif(t('vault.toast.requeued'), url))
    .catch(e => showNotif(t('common.error'), e.message, 'error')), [selectedFolder, showNotif]);

  return {
    ...props,
    budgets,
    // the folder cards
    folderMosaics, mosaicRef, gridScale, vaultScale, setScale, refreshAll, syncAll,
    cardMenuData, setCardMenuData, cardMenuRef,
    openFolderStats, generateArchive, handleVaultRemove, handleVaultRename, pickMoveTarget,
    handleWatchFolder, confirmWatchFolder, watchArchivePrompt, setWatchArchivePrompt,
    dragOver, handleDragOver, handleDragLeave, handleDrop, dropModal, setDropModal,
    // dialogs
    linkPlModal, setLinkPlModal, syncModal, setSyncModal, renameModal, setRenameModal, dupModal, setDupModal,
    moveModal, setMoveModal, handleMove,
    folderStatsModal, setFolderStatsModal, folderStatsData, budgetInput, setBudgetInput, handleSetBudget,
    cleanupData, loadCleanupCandidates, deleteCleanupCandidate,
    // the open folder
    folderName, selectedFolderMeta, libEntry, lastSynced, canSync, syncingId, handleSync, syncReport, retrySyncItem,
    taggableCount, retagOpen, setRetagOpen, retagging, handleRetag,
    songsWithoutLyrics, lyricsRun, handleLyrics, handleSavePlaylist,
    lengthsRun, handleLengths, shortFound, setShortFound, fetchShortFiles,
    files, shownFiles, fileBlocks, renderedFolders, loading, loadFolder, fileThumbs, fileThumbUrl, vaultSearch, setVaultSearch, vaultSort, setVaultSort,
    handleOpenFile, handleOpenFolder, handleDeleteFile, deleteConfirm, setDeleteConfirm, confirmDelete,
    ctxMenu, setCtxMenu, ctxMenuRef, previewFile, setPreviewFile,
    // RANDOMIZE / PLAY ALL
    randomizerCount, setRandomizerCount, randomizedFiles, setRandomizedFiles, handleRandomize, handlePlayAll,
    handlePlayRandom,
    // selecting files (click, Ctrl/⌘, Shift, the rectangle)
    filesBoxRef, marquee, onFileClick, selectedFiles, setSelectedFiles, selectionMode, setSelectionMode, showChecks,
    handlePlaySelected, deleteManyConfirm, setDeleteManyConfirm, handleDeleteSelected,
  };
}
