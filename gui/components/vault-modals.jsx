// Vault dialogs: add/link/sync/rename playlists, duplicate finder.
'use strict';

import { API } from '../lib/api.js';
import { pickFile, pickFolder } from '../lib/files.js';
import { fmtBytes, qualityName } from '../lib/util.js';
import { t, tp } from '../lib/i18n.js';
import { FormatToggles, Modal } from './common.jsx';
import { defaultToggles, togglesFrom } from '../lib/formats.js';
import { AUDIO_FORMATS, CONTAINERS, QUALITIES } from '../lib/constants.js';

// The form fields' sample values: a link and a Windows path read the same in every language
const PLAYLIST_URL_EXAMPLE = 'https://youtube.com/playlist?list=...';
const FOLDER_EXAMPLE = 'C:\\Users\\...';

// ADD ONLY / MIRROR DESTRUCTIVE, in the Add and Sync dialogs
function SyncModePills({ mode, setMode }) {
  return (
    <div className="pills">
      <div className={'pill' + (mode === 'add' ? ' active' : '')} onClick={() => setMode('add')}>{t('vaultDialogs.format.addOnly')}</div>
      <div className={'pill' + (mode === 'mirror' ? ' active' : '')} onClick={() => setMode('mirror')}>
        {t('vaultDialogs.format.mirror') + ' '}<span style={{ color: 'var(--warn)', fontSize: 9.5 }}>{t('vaultDialogs.format.destructive')}</span>
      </div>
    </div>
  );
}

export function AddVaultModal({ config, onClose, onSaved, showNotif }) {
  const [name, setName] = React.useState('');
  const [urls, setUrls] = React.useState(['']);
  const [folder, setFolder] = React.useState('');
  const [mediaType, setMediaType] = React.useState('video');
  // Config → DOWNLOAD DEFAULTS, as in the Feed
  const [quality, setQuality] = React.useState(config?.default_quality || '1080p');
  const [container, setContainer] = React.useState(config?.default_container || 'mp4');
  const [audioFmt, setAudioFmt] = React.useState(config?.default_audio_format || 'mp3');
  const [mode, setMode] = React.useState('add');
  const [toggles, setToggles] = React.useState(defaultToggles);
  const [saving, setSaving] = React.useState(false);

  const browseFolder = () => {
    pickFolder(folder || '').then(path => { if (path) setFolder(path); });
  };

  const handleSave = () => {
    if (!name.trim()) { showNotif(t('common.error'), t('vaultDialogs.add.nameRequired'), 'error'); return; }
    const validUrls = urls.map(u => u.trim()).filter(Boolean);
    setSaving(true);
    // Save library entry with the first URL (primary), link all URLs to vault_playlists
    API.post('/api/library', {
      name: name.trim(),
      url: validUrls[0] || '',
      extra_urls: validUrls.slice(1),
      // Same rule as the Feed's "create new vault entry": a picked folder is
      // used as-is, no folder means a subfolder of the download folder (the
      // server fills that in). This dialog used to nest a picked folder.
      folder: folder.trim(),
      folder_name: name.trim(),
      use_subfolder: !folder.trim(),
      quality: mediaType === 'audio' ? 'best' : quality,
      container,
      audio_format: audioFmt,
      mode: mediaType === 'audio' ? 'AUDIO' : 'VIDEO',
      sync_mode: mode,
      ...toggles,
    }).then(() => onSaved())
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setSaving(false));
  };

  return (
    <Modal
      title={t('vaultDialogs.add.title')}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.cancel')}</button>
          <button className="btn btn-primary btn-sm" onClick={handleSave} disabled={saving}>
            {saving ? t('vaultDialogs.add.saving') : t('vaultDialogs.add.go')}
          </button>
        </>
      }
    >
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.add.name')}</div>
        <input className="form-input" value={name} onChange={e => setName(e.target.value)} placeholder={t('vaultDialogs.add.namePlaceholder')} />
      </div>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.add.urls')}</div>
        {urls.map((u, i) => (
          <div key={i} className="input-row" style={{ marginBottom: 4 }}>
            <input className="form-input" value={u}
              onChange={e => setUrls(prev => prev.map((x, j) => j === i ? e.target.value : x))}
              placeholder={PLAYLIST_URL_EXAMPLE} />
            {urls.length > 1 && (
              <button className="btn btn-secondary btn-sm" style={{ flexShrink: 0 }}
                onClick={() => setUrls(prev => prev.filter((_, j) => j !== i))}>✕</button>
            )}
          </div>
        ))}
        <button className="btn btn-secondary btn-sm" style={{ marginTop: 4 }}
          onClick={() => setUrls(prev => [...prev, ''])}>{t('vaultDialogs.add.addUrl')}</button>
      </div>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.add.folder')}</div>
        <div className="input-row">
          <input className="form-input" value={folder} onChange={e => setFolder(e.target.value)} placeholder={FOLDER_EXAMPLE} />
          <button className="btn btn-secondary btn-sm" onClick={browseFolder}>{t('folders.browse')}</button>
        </div>
      </div>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.format.mediaType')}</div>
        <div className="opts-tabs" style={{ marginTop: 0 }}>
          <div className={'opts-tab' + (mediaType === 'video' ? ' active' : '')} onClick={() => setMediaType('video')}>{t('feed.options.video')}</div>
          <div className={'opts-tab' + (mediaType === 'audio' ? ' active' : '')} onClick={() => setMediaType('audio')}>{t('feed.options.audio')}</div>
        </div>
      </div>
      {mediaType === 'video' ? (
        <>
          <div className="form-row">
            <div className="form-label">{t('feed.options.quality')}</div>
            <div className="pills">
              {QUALITIES.map(q => (
                <div key={q} className={'pill' + (quality === q ? ' active' : '')} onClick={() => setQuality(q)}>{qualityName(q)}</div>
              ))}
            </div>
          </div>
          <div className="form-row">
            <div className="form-label">{t('feed.options.container')}</div>
            <div className="pills">
              {CONTAINERS.map(c => (
                <div key={c} className={'pill' + (container === c ? ' active' : '')} onClick={() => setContainer(c)}>{c.toUpperCase()}</div>
              ))}
            </div>
          </div>
        </>
      ) : (
        <div className="form-row">
          <div className="form-label">{t('feed.options.format')}</div>
          <div className="pills">
            {AUDIO_FORMATS.map(f => (
              <div key={f} className={'pill' + (audioFmt === f ? ' active' : '')} onClick={() => setAudioFmt(f)}>{f.toUpperCase()}</div>
            ))}
          </div>
        </div>
      )}
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.format.syncMode')}</div>
        <SyncModePills mode={mode} setMode={setMode} />
        <div data-testid="mirror-hint" style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)', marginTop: 6 }}>
          {t('vaultDialogs.format.mirrorHint')}
        </div>
      </div>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.format.options')}</div>
        <FormatToggles values={toggles} media={mediaType === 'audio' ? 'audio' : 'video'}
          onChange={(key, value) => setToggles(prev => ({ ...prev, [key]: value }))} />
      </div>
    </Modal>
  );
}

export function LinkPlaylistModal({ folder, onClose, showNotif }) {
  const [playlists, setPlaylists] = React.useState([]);
  const [newUrl, setNewUrl] = React.useState('');
  const [saving, setSaving] = React.useState(false);
  const [importing, setImporting] = React.useState(false);

  React.useEffect(() => {
    API.get('/api/vault/playlists?path=' + encodeURIComponent(folder.path))
      .then(d => setPlaylists(d.playlists || []))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [folder.path, showNotif]);

  const handleAdd = () => {
    const u = newUrl.trim();
    if (!u) return;
    setSaving(true);
    API.post('/api/vault/playlists', { path: folder.path, url: u })
      .then(d => { setPlaylists(d.playlists || []); setNewUrl(''); })
      .catch(e => showNotif(t('common.error'), e.message, 'error'))
      .finally(() => setSaving(false));
  };

  const handleUnlink = (url) => {
    API.del('/api/vault/playlists', { path: folder.path, url })
      .then(() => setPlaylists(pl => pl.filter(p => p !== url)))
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  const handleImportFile = () => {
    setImporting(true);
    pickFile('.txt')
      .then(path => {
        if (!path) { setImporting(false); return; }
        return API.post('/api/read-url-file', { path })
          .then(r => {
            const urls = r.urls || [];
            if (!urls.length) { showNotif(t('feed.toast.noUrls'), t('vaultDialogs.link.noUrlsText'), 'error'); setImporting(false); return; }
            const fmt = r.format === 'archive' ? t('vaultDialogs.link.archive') : t('vaultDialogs.link.urlList');
            return urls.reduce((chain, url) =>
              chain.then(() => API.post('/api/vault/playlists', { path: folder.path, url }))
            , Promise.resolve())
              .then(() => API.get('/api/vault/playlists?path=' + encodeURIComponent(folder.path)))
              .then(d2 => { setPlaylists(d2.playlists || []); showNotif(t('feed.toast.imported'), t('vaultDialogs.link.importedText', { count: urls.length, format: fmt }), 'success'); });
          });
      })
      .catch(e => showNotif(t('common.error'), e.message || t('vaultDialogs.link.importFailed'), 'error'))
      .finally(() => setImporting(false));
  };

  return (
    <Modal title={t('vaultDialogs.link.title', { name: folder.name.toUpperCase() })} onClose={onClose} footer={
      <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
    }>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.link.url')}</div>
        <div className="input-row">
          <input className="form-input" value={newUrl} onChange={e => setNewUrl(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handleAdd()}
            placeholder={PLAYLIST_URL_EXAMPLE} />
          <button className="btn btn-primary btn-sm" onClick={handleAdd} disabled={saving || !newUrl.trim()}>{t('vaultDialogs.link.go')}</button>
          <button className="btn btn-secondary btn-sm" onClick={handleImportFile} disabled={importing} title={t('vaultDialogs.link.fromFileHint')}>
            {importing ? '...' : t('vaultDialogs.link.fromFile')}
          </button>
        </div>
      </div>
      {playlists.length > 0 && (
        <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 6 }}>
          {playlists.map(pl => (
            <div key={pl} style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'var(--bg3)', padding: '6px 10px' }}>
              <span style={{ flex: 1, fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{pl}</span>
              <span style={{ cursor: 'pointer', color: 'var(--danger)', fontSize: 12, flexShrink: 0 }} onClick={() => handleUnlink(pl)}>✕</span>
            </div>
          ))}
        </div>
      )}
      {playlists.length === 0 && (
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)', textAlign: 'center', padding: '12px 0' }}>{t('vaultDialogs.link.none')}</div>
      )}
    </Modal>
  );
}

export function SyncPlaylistModal({ folder, onClose, showNotif, onRefreshVault, isDownloading, onSyncStart }) {
  const [playlists, setPlaylists] = React.useState(null);
  const [selectedPlaylists, setSelectedPlaylists] = React.useState(null);
  const [syncMode, setSyncMode] = React.useState('add');
  const [syncMediaType, setSyncMediaType] = React.useState('video');
  const [syncQuality, setSyncQuality] = React.useState('1080p');
  const [syncContainer, setSyncContainer] = React.useState('mp4');
  const [syncAudioFmt, setSyncAudioFmt] = React.useState('mp3');
  const [syncToggles, setSyncToggles] = React.useState(defaultToggles);
  const [syncing, setSyncing] = React.useState(false);
  const [mirrorPreview, setMirrorPreview] = React.useState(null);
  const [previewing, setPreviewing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  const [conflictDialog, setConflictDialog] = React.useState(false);
  // Format choices are the folder's settings: saved as they change (not only
  // by this dialog's SYNC NOW), so the folder's own SYNC NOW, SYNC ALL and
  // auto-sync use them too. Loading them when the dialog opens saves nothing.
  const [formatTouched, setFormatTouched] = React.useState(false);
  const choose = setter => value => { setter(value); setFormatTouched(true); };

  // Auto-sync schedule for this folder ('inherit' follows the Config default)
  const [schedule, setSchedule] = React.useState(null);
  const [autoSyncEnabled, setAutoSyncEnabled] = React.useState(false);

  React.useEffect(() => {
    API.get('/api/vault/playlists?path=' + encodeURIComponent(folder.path))
      .then(d => {
        const pls = d.playlists || [];
        setPlaylists(pls);
        setSelectedPlaylists(new Set(pls));
        // A playlist added as MIRROR opens on MIRROR: SYNC NOW previews first
        if (d.sync_mode === 'mirror') setSyncMode('mirror');
        const f = d.sync_format || {};
        if (f.sync_audio !== undefined) setSyncMediaType(f.sync_audio ? 'audio' : 'video');
        if (f.quality) setSyncQuality(f.quality);
        if (f.container) setSyncContainer(f.container);
        if (f.audio_format) setSyncAudioFmt(f.audio_format);
        setSyncToggles(togglesFrom(f));
      })
      .catch(() => { setPlaylists([]); setSelectedPlaylists(new Set()); });
    API.get('/api/config').then(c => {
      const map = c.vault_sync_schedule || {};
      setSchedule(map[folder.path] || 'default');
      setAutoSyncEnabled(c.auto_sync_enabled === true);
    }).catch(() => {});
  }, [folder.path]);

  const updateSchedule = (val) => {
    setSchedule(val);
    // The setting holds every folder's schedule: read now, or one that hadn't come (or had changed) was lost
    API.get('/api/config').then(c => {
      const next = { ...c.vault_sync_schedule };
      if (val === 'default') delete next[folder.path];
      else next[folder.path] = val;
      return API.post('/api/config', { vault_sync_schedule: next });
    })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };

  const buildFmtOpts = () => ({
    // sync_audio sent explicitly both ways — the backend otherwise falls
    // back to the library entry's saved mode
    ...(syncMediaType === 'audio'
      ? { sync_audio: true, audio_format: syncAudioFmt }
      : { sync_audio: false, quality: syncQuality, container: syncContainer }),
    ...syncToggles,
  });

  React.useEffect(() => {
    if (!formatTouched) return;
    API.post('/api/vault/sync-format', { path: folder.path, ...buildFmtOpts() })
      .catch(e => showNotif(t('vaultDialogs.sync.optionsNotSaved'), e.message, 'error'));
  }, [formatTouched, syncMediaType, syncQuality, syncContainer, syncAudioFmt, syncToggles]);

  const doSync = (fmtOpts) => {
    const activePlaylists = playlists.filter(p => !selectedPlaylists || selectedPlaylists.has(p));
    if (!activePlaylists.length) { showNotif(t('vaultDialogs.sync.noPlaylists'), t('vaultDialogs.sync.selectOne'), 'error'); return; }
    setSyncing(true);
    API.post('/api/vault/sync', { path: folder.path, mode: syncMode, playlist_urls: activePlaylists, ...fmtOpts })
      .then(() => {
        const label = t('vaultDialogs.sync.label', { name: folder.name, count: activePlaylists.length });
        showNotif(t('vaultDialogs.sync.queued'), label, 'success');
        // The sync reads its playlists when it starts and lists them in the Queue (sync_plan)
        onSyncStart && onSyncStart(label);
        onRefreshVault && onRefreshVault();
        onClose();
      })
      .catch(e => showNotif(t('common.error'), e.message || t('vaultDialogs.sync.failed'), 'error'))
      .finally(() => setSyncing(false));
  };

  const handleSync = () => {
    const fmtOpts = buildFmtOpts();
    if (syncMode === 'mirror') {
      setPreviewing(true);
      API.post('/api/vault/mirror-preview', { path: folder.path })
        .then(d => { setMirrorPreview({ ...d, fmtOpts }); setPreviewing(false); })
        .catch(e => { showNotif(t('common.error'), e.message || t('vaultDialogs.sync.previewFailed'), 'error'); setPreviewing(false); });
      return;
    }
    if (isDownloading) {
      setConflictDialog(true);
      return;
    }
    doSync(fmtOpts);
  };

  const handleMirrorConfirm = () => {
    setConfirming(true);
    const pathsToDelete = (mirrorPreview?.to_delete || []).map(f => f.path);
    const fmtOpts = mirrorPreview?.fmtOpts || buildFmtOpts();
    const activePlaylists = playlists ? playlists.filter(p => !selectedPlaylists || selectedPlaylists.has(p)) : [];
    let removed = { deleted: 0, errors: [] };
    API.post('/api/vault/mirror-confirm', { path: folder.path, paths: pathsToDelete })
      .then(r => { removed = r; })
      .then(() => API.post('/api/vault/sync', { path: folder.path, mode: 'add', playlist_urls: activePlaylists.length ? activePlaylists : undefined, ...fmtOpts }))
      .then(() => {
        const label = t('vaultDialogs.mirror.label', { name: folder.name });
        showNotif(t('vaultDialogs.mirror.done'), t('vaultDialogs.mirror.doneText', { count: removed.deleted }), 'success');
        if (removed.errors && removed.errors.length) {
          showNotif(t('vault.toast.notDeleted'), t('vault.toast.notDeletedText', { count: removed.errors.length }), 'error');
        }
        onSyncStart && onSyncStart(label);
        onRefreshVault && onRefreshVault();
        onClose();
      })
      .catch(e => showNotif(t('common.error'), e.message || t('vaultDialogs.mirror.failed'), 'error'))
      .finally(() => setConfirming(false));
  };

  const hasPlaylist = playlists && playlists.length > 0;

  // Mirror confirm step
  if (mirrorPreview) {
    const toDelete = mirrorPreview.to_delete || [];
    const toAddCount = mirrorPreview.to_add_count || 0;
    const unchangedCount = mirrorPreview.unchanged_count || 0;
    return (
      <Modal title={t('vaultDialogs.mirror.title', { name: folder.name.toUpperCase() })} onClose={onClose} footer={
        <>
          <button className="btn btn-secondary btn-sm" onClick={() => setMirrorPreview(null)}>{t('common.back')}</button>
          <button className="btn btn-danger btn-sm" onClick={handleMirrorConfirm} disabled={confirming}>
            {confirming ? t('vaultDialogs.mirror.applying') : t('vaultDialogs.mirror.apply')}
          </button>
        </>
      }>
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, padding: '6px 0', borderBottom: '1px solid var(--border)', marginBottom: 8 }}>
          {toAddCount > 0 && <div style={{ color: 'var(--accent)' }}>{tp('vaultDialogs.mirror.add', { count: toAddCount })}</div>}
          {toDelete.length > 0 && <div style={{ color: 'var(--danger)' }}>{tp('vaultDialogs.mirror.delete', { count: toDelete.length })}</div>}
          {unchangedCount > 0 && <div style={{ color: 'var(--t4)' }}>{tp('vaultDialogs.mirror.same', { count: unchangedCount })}</div>}
          {(mirrorPreview.fetch_errors || []).length > 0 ? (
            <div style={{ color: 'var(--warn)' }}>
              {tp('vaultDialogs.mirror.unread', { count: mirrorPreview.fetch_errors.length })}
            </div>
          ) : mirrorPreview.no_deletions_reason === 'not_youtube' ? (
            <div style={{ color: 'var(--warn)' }}>{t('vaultDialogs.mirror.notYoutube')}</div>
          ) : toAddCount === 0 && toDelete.length === 0 && (
            <div style={{ color: 'var(--t3)' }}>{t('vaultDialogs.mirror.noChanges')}</div>
          )}
        </div>
        {toDelete.length > 0 && (
          <div style={{ maxHeight: 180, overflow: 'auto' }}>
            {toDelete.map((f, i) => (
              <div key={i} style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--danger)', padding: '2px 0', borderBottom: '1px solid var(--border)' }}>
                {f.name} <span style={{ color: 'var(--t4)' }}>({fmtBytes(f.size)})</span>
              </div>
            ))}
          </div>
        )}
      </Modal>
    );
  }

  return (
    <Modal title={t('vaultDialogs.sync.title', { name: folder.name.toUpperCase() })} onClose={onClose} footer={
      hasPlaylist ? (
        <>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
          <button className="btn btn-primary btn-sm" onClick={handleSync} disabled={syncing || previewing}>
            {previewing ? t('vaultDialogs.sync.checking') : syncing ? t('vaultDialogs.sync.syncing')
              : syncMode === 'mirror' ? t('vaultDialogs.sync.previewMirror') : t('vaultDialogs.sync.syncNow')}
          </button>
        </>
      ) : (
        <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
      )
    }>
      {playlists === null ? (
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)', textAlign: 'center', padding: '12px 0' }}>{t('vaultDialogs.sync.loading')}</div>
      ) : !hasPlaylist ? (
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)', textAlign: 'center', padding: '12px 0' }}>
          {t('vaultDialogs.sync.noPlaylist')}
        </div>
      ) : (
        <>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.sync.linked', { count: playlists.length })}</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3, padding: '4px 0' }}>
              {playlists.map((pl, i) => {
                const checked = !selectedPlaylists || selectedPlaylists.has(pl);
                return (
                  <label key={i} style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                    <input type="checkbox" checked={checked} onChange={e => {
                      setSelectedPlaylists(prev => {
                        const next = new Set(prev);
                        e.target.checked ? next.add(pl) : next.delete(pl);
                        return next;
                      });
                    }} />
                    <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: checked ? 'var(--accent)' : 'var(--t4)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{pl}</span>
                  </label>
                );
              })}
            </div>
          </div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.format.mediaType')}</div>
            <div className="opts-tabs" style={{ marginTop: 0 }}>
              <div className={'opts-tab' + (syncMediaType === 'video' ? ' active' : '')} onClick={() => choose(setSyncMediaType)('video')}>{t('feed.options.video')}</div>
              <div className={'opts-tab' + (syncMediaType === 'audio' ? ' active' : '')} onClick={() => choose(setSyncMediaType)('audio')}>{t('feed.options.audio')}</div>
            </div>
          </div>
          {syncMediaType === 'video' ? (
            <>
              <div className="form-row">
                <div className="form-label">{t('feed.options.quality')}</div>
                <div className="pills">
                  {QUALITIES.map(q => (
                    <div key={q} className={'pill' + (syncQuality === q ? ' active' : '')} onClick={() => choose(setSyncQuality)(q)}>{qualityName(q)}</div>
                  ))}
                </div>
              </div>
              <div className="form-row">
                <div className="form-label">{t('feed.options.container')}</div>
                <div className="pills">
                  {CONTAINERS.map(c => (
                    <div key={c} className={'pill' + (syncContainer === c ? ' active' : '')} onClick={() => choose(setSyncContainer)(c)}>{c.toUpperCase()}</div>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="form-row">
              <div className="form-label">{t('feed.options.format')}</div>
              <div className="pills">
                {AUDIO_FORMATS.map(f => (
                  <div key={f} className={'pill' + (syncAudioFmt === f ? ' active' : '')} onClick={() => choose(setSyncAudioFmt)(f)}>{f.toUpperCase()}</div>
                ))}
              </div>
            </div>
          )}
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.format.syncMode')}</div>
            <SyncModePills mode={syncMode} setMode={setSyncMode} />
          </div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.sync.schedule')}</div>
            <div className="pills">
              {[['default', 'scheduleDefault'], ['off', 'scheduleOff'], ['6h', 'schedule6h'], ['daily', 'scheduleDaily'], ['weekly', 'scheduleWeekly']].map(([val, label]) => (
                <div key={val} className={'pill' + (schedule === val ? ' active' : '')} onClick={() => updateSchedule(val)}>{t('vaultDialogs.sync.' + label)}</div>
              ))}
            </div>
            {!autoSyncEnabled && schedule !== null && (
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--warn)', marginTop: 4 }}>
                {t('vaultDialogs.sync.autoOff')}
              </div>
            )}
          </div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.format.options')}</div>
            <FormatToggles values={syncToggles} media={syncMediaType === 'audio' ? 'audio' : 'video'}
              onChange={(key, value) => choose(setSyncToggles)(prev => ({ ...prev, [key]: value }))} />
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)', marginTop: 6 }}>
              {t('vaultDialogs.sync.saved')}
            </div>
          </div>
        </>
      )}
      {conflictDialog && (
        <div style={{ marginTop: 12, padding: '10px 12px', background: 'var(--bg3)', border: '1px solid var(--warn)', borderRadius: 4 }}>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--warn)', marginBottom: 8 }}>
            {t('vaultDialogs.sync.busy')}
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn btn-primary btn-sm" onClick={() => { setConflictDialog(false); doSync(buildFmtOpts()); }}>
              {t('vaultDialogs.sync.queueSync')}
            </button>
            <button className="btn btn-secondary btn-sm" onClick={() => setConflictDialog(false)}>
              {t('common.cancel')}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function DuplicatesModal({ onClose, showNotif, onRefreshVault }) {
  const [data, setData] = React.useState(null);
  const [deleting, setDeleting] = React.useState(false);

  const load = React.useCallback(() => {
    setData(null);
    API.get('/api/vault/duplicates')
      .then(setData)
      .catch(e => { showNotif(t('common.error'), e.message, 'error'); setData({ groups: [] }); });
  }, [showNotif]);

  React.useEffect(() => { load(); }, [load]);

  // Each group is sorted largest-first by the server; keep the largest copy
  const deleteSmaller = (groups) => {
    const targets = groups.flatMap(g => g.copies.slice(1));
    if (!targets.length) return;
    setDeleting(true);
    Promise.all(targets.map(c => API.del('/api/vault/file', { path: c.path }).then(() => true, () => false)))
      .then(results => {
        const deleted = results.filter(Boolean).length;
        const failed = results.length - deleted;
        if (deleted) showNotif(t('vaultDialogs.dupes.deduplicated'), t('vaultDialogs.dupes.deletedCopies', { count: deleted }), 'success');
        if (failed) showNotif(t('vault.toast.notDeleted'), t('vaultDialogs.dupes.notDeletedCopies', { count: failed }), 'error');
        onRefreshVault && onRefreshVault();
        load();
      })
      .finally(() => setDeleting(false));
  };

  const groups = (data && data.groups) || [];

  return (
    <Modal title={t('vaultDialogs.dupes.title')} onClose={onClose} footer={
      <>
        <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
        {groups.length > 0 && (
          <button className="btn btn-danger btn-sm" disabled={deleting} onClick={() => deleteSmaller(groups)}>
            {deleting ? t('vaultDialogs.dupes.deleting') : t('vaultDialogs.dupes.deleteAll', { size: fmtBytes(data.total_wasted_bytes) })}
          </button>
        )}
      </>
    }>
      {data === null ? (
        <div style={{ padding: 24, textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)' }}>
          {t('vaultDialogs.dupes.scanning')}
        </div>
      ) : groups.length === 0 ? (
        <div style={{ padding: 24, textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)' }}>
          {t('vaultDialogs.dupes.none')}
        </div>
      ) : (
        <div style={{ maxHeight: 320, overflow: 'auto' }}>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--warn)', marginBottom: 8 }}>
            {tp('vaultDialogs.dupes.summary', { count: groups.length, size: fmtBytes(data.total_wasted_bytes) })}
          </div>
          {groups.map(g => (
            <div key={g.video_id} style={{ marginBottom: 10, borderBottom: '1px solid var(--border)', paddingBottom: 6 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--accent)' }}>[{g.video_id}]</span>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--t4)' }}>{tp('vaultDialogs.dupes.copies', { count: g.copies.length, size: fmtBytes(g.wasted_bytes) })}</span>
                <button className="btn btn-danger btn-sm" style={{ marginLeft: 'auto', padding: '2px 6px', fontSize: 9.5 }} disabled={deleting}
                  onClick={() => deleteSmaller([g])}>{t('vaultDialogs.dupes.deleteSmaller')}</button>
              </div>
              {g.copies.map((c, i) => (
                <div key={c.path} style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: i === 0 ? 'var(--success)' : 'var(--t3)', padding: '2px 0 0 12px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={c.path}>
                  {i === 0 ? t('vaultDialogs.dupes.keep') : t('vaultDialogs.dupes.drop')}{c.name} · {fmtBytes(c.size)} · {c.folder}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}

export function RenameVaultModal({ folder, initialName, onClose, onSave }) {
  const [name, setName] = React.useState(initialName || '');
  return (
    <Modal title={t('vaultDialogs.rename.title', { name: (folder.name || '').toUpperCase() })} onClose={onClose} footer={
      <>
        <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.cancel')}</button>
        <button className="btn btn-primary btn-sm" onClick={() => { if (name.trim()) onSave(name.trim()); }}>{t('common.save')}</button>
      </>
    }>
      <div className="form-row">
        <div className="form-label">{t('vaultDialogs.rename.name')}</div>
        <input className="form-input" value={name} onChange={e => setName(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && name.trim() && onSave(name.trim())}
          autoFocus />
      </div>
    </Modal>
  );
}

// The Feed's "save this playlist to the vault?" step before a playlist download
export function VaultLinkPromptModal({ info, url, config, opts, onClose, onJustDownload, onLinkAndDownload, showNotif }) {
  const isAudio = opts.mode === 'audio';
  // What future syncs of the folder should download: the options chosen now
  const syncFormat = {
    sync_audio: isAudio, audio_format: opts.audio_format, audio_quality: opts.audio_quality,
    quality: opts.quality, container: opts.container,
    ...togglesFrom(opts),
  };
  // Library mode keeps mellow_archive.txt, so items already in the folder are
  // skipped now and on every later sync
  const downloadInto = (folderPath) => onLinkAndDownload({ output_dir: folderPath, mode: 'library', sync_audio: isAudio });
  const [step, setStep] = React.useState('choose'); // 'choose' | 'link-existing' | 'create-new'
  const [vaultFolders, setVaultFolders] = React.useState([]);
  const [selectedFolder, setSelectedFolder] = React.useState('');
  const [newName, setNewName] = React.useState((info && info.title) ? info.title.slice(0, 40) : '');
  const [newFolder, setNewFolder] = React.useState('');
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (step === 'link-existing') {
      API.get('/api/vault').then(d => setVaultFolders(d.folders || [])).catch(() => {});
    }
  }, [step]);

  const browseNewFolder = () => {
    pickFolder().then(path => { if (path) setNewFolder(path); });
  };

  const handleLinkExisting = () => {
    if (!selectedFolder) return;
    setSaving(true);
    // Actually link the playlist, so the folder's Sync picks it up later
    API.post('/api/vault/playlists', { path: selectedFolder, url: url.trim(), sync_format: syncFormat })
      .then(() => {
        showNotif(t('vaultDialogs.prompt.linked'), t('vaultDialogs.prompt.linkedText', { folder: selectedFolder.split(/[\\/]/).pop() }), 'success');
        downloadInto(selectedFolder);
      })
      .catch(e => { showNotif(t('common.error'), e.message, 'error'); setSaving(false); });
  };

  const handleCreateNew = () => {
    const name = newName.trim();
    if (!name) { showNotif(t('common.error'), t('vaultDialogs.prompt.nameRequired'), 'error'); return; }
    setSaving(true);
    API.post('/api/library', {
      name, url: url.trim(),
      // A picked folder is used as-is; otherwise a subfolder of the download folder
      folder: newFolder || config.output_dir || '',
      folder_name: name, use_subfolder: !newFolder,
      mode: isAudio ? 'AUDIO' : 'VIDEO', quality: opts.quality, container: opts.container,
      audio_format: opts.audio_format, sync_mode: 'add',
      ...togglesFrom(opts),
    }).then(entry => {
      // Also remember the full format (incl. bitrate, which library entries
      // don't store) for the folder's future syncs
      return API.post('/api/vault/playlists', { path: entry.folder_path, url: url.trim(), sync_format: syncFormat })
        .then(() => entry);
    }).then(entry => {
      showNotif(t('vaultDialogs.prompt.added'), t('vaultDialogs.prompt.addedText', { name }), 'success');
      downloadInto(entry.folder_path);
    }).catch(e => { showNotif(t('common.error'), e.message, 'error'); setSaving(false); });
  };

  return (
    <Modal title={t('vaultDialogs.prompt.title')} onClose={onClose} footer={null}>
      {step === 'choose' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)', textAlign: 'center', marginBottom: 6 }}>
            {t('vaultDialogs.prompt.ask')}
          </div>
          <button className="btn btn-secondary btn-sm" style={{ width: '100%' }} onClick={() => setStep('link-existing')}>{t('vaultDialogs.prompt.linkExisting')}</button>
          <button className="btn btn-secondary btn-sm" style={{ width: '100%' }} onClick={() => setStep('create-new')}>{t('vaultDialogs.prompt.createNew')}</button>
          <button className="btn btn-primary btn-sm" style={{ width: '100%' }} onClick={onJustDownload}>{t('vaultDialogs.prompt.justDownload')}</button>
        </div>
      )}
      {step === 'link-existing' && (
        <div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.prompt.selectFolder')}</div>
            <select className="sel" style={{ width: '100%' }} value={selectedFolder} onChange={e => setSelectedFolder(e.target.value)}>
              <option value="">{t('vaultDialogs.prompt.selectPlaceholder')}</option>
              {vaultFolders.map(f => <option key={f.path} value={f.path}>{f.name}</option>)}
            </select>
          </div>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
            <button className="btn btn-secondary btn-sm" onClick={() => setStep('choose')}>{t('common.back')}</button>
            <button className="btn btn-primary btn-sm" onClick={handleLinkExisting} disabled={!selectedFolder || saving}>
              {saving ? t('vaultDialogs.prompt.linking') : t('vaultDialogs.prompt.linkAndDownload')}
            </button>
          </div>
        </div>
      )}
      {step === 'create-new' && (
        <div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.prompt.entryName')}</div>
            <input className="form-input" value={newName} onChange={e => setNewName(e.target.value)} placeholder={t('vaultDialogs.add.namePlaceholder')} />
          </div>
          <div className="form-row">
            <div className="form-label">{t('vaultDialogs.prompt.folder')}</div>
            <div className="input-row">
              <input className="form-input" value={newFolder} onChange={e => setNewFolder(e.target.value)} placeholder={t('vaultDialogs.prompt.folderPlaceholder')} />
              <button className="btn btn-secondary btn-sm" onClick={browseNewFolder}>{t('folders.browse')}</button>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
            <button className="btn btn-secondary btn-sm" onClick={() => setStep('choose')}>{t('common.back')}</button>
            <button className="btn btn-primary btn-sm" onClick={handleCreateNew} disabled={saving || !newName.trim()}>
              {saving ? t('vaultDialogs.prompt.saving') : t('vaultDialogs.prompt.createAndDownload')}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}
