// Theme Studio's Vault: the LIBRARY (gui/themes/studio/DIRECTION.md). The folders are a typographic index
// (name, the count set big, size, last sync, playlist); an open folder is a photo library's grid: grey cells
// with the picture centred and its number in the corner (SM/MD/LG), or a numbered list. The logic is
// useVaultPage (pages/vault-logic.js); dialogs and menus are the Vault's shared ones.
'use strict';

import { fmtBytes, fmtDate, fmtWait, timeAgo } from '../../lib/util.js';
import { LyricsMark, MediaMark } from '../../components/media-mark.jsx';
import { t } from '../../lib/i18n.js';
import { MISSING_HINT, isVideoExt } from '../../pages/vault-logic.js';
import { SyncReport, VaultFolderDialogs, VaultRootDialogs } from '../../pages/vault.jsx';
import { BlankSheet, Dot, Readout, Rule, SectionHead } from './ornaments.jsx';

const stem = name => name.replace(/\.[^.]+$/, '');

export function StudioVaultView(props) {
  const {
    vaultFolders, selectedFolder, setSelectedFolder, onAddVault, budgets, folderMosaics, gridScale, vaultScale, setScale,
    refreshAll, syncAll, cardMenuData, setCardMenuData, pickMoveTarget, handleWatchFolder, dragOver, handleDragOver,
    handleDragLeave, handleDrop, setSyncModal, setDupModal, folderName, selectedFolderMeta, libEntry, lastSynced, canSync,
    syncingId, handleSync, syncReport, retrySyncItem, taggableCount, setRetagOpen, files, shownFiles, loading, loadFolder,
    fileThumbs, fileThumbUrl, vaultSearch, setVaultSearch, vaultSort, setVaultSort, handleOpenFolder, setCtxMenu,
    randomizerCount, setRandomizerCount, randomizedFiles, setRandomizedFiles, handleRandomize, handlePlayAll,
    handlePlayRandom, filesBoxRef, marquee, onFileClick, selectedFiles, setSelectedFiles, selectionMode, setSelectionMode,
    showChecks, handlePlaySelected, setDeleteManyConfirm,
    songsWithoutLyrics, lyricsRun, handleLyrics, handleSavePlaylist, lengthsRun, handleLengths,
  } = props;
  const totalFiles = vaultFolders.reduce((n, f) => n + (f.item_count || 0), 0);
  const totalBytes = vaultFolders.reduce((n, f) => n + (f.size_bytes || 0), 0);
  const menu = (e, folder) => {
    e.stopPropagation();
    if (cardMenuData && cardMenuData.folder.path === folder.path) { setCardMenuData(null); return; }
    const rect = e.currentTarget.getBoundingClientRect();
    setCardMenuData({ folder, top: rect.bottom + 4, right: window.innerWidth - rect.right });
  };
  const fileMenu = (e, file) => {
    e.stopPropagation();
    const rect = e.currentTarget.getBoundingClientRect();
    setCtxMenu({ file, x: rect.right, y: rect.bottom });
  };
  const marks = file => {
    const picked = selectedFiles.has(file.path);
    const rand = randomizedFiles && randomizedFiles.some(f => f.path === file.path);
    return (rand && !picked ? ' rand' : '') + (picked ? ' sel' : '');
  };

  if (!selectedFolder) {
    return (
      <div className={'content active st-page st-library' + (dragOver ? ' drag-over' : '')}
        onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
        <div className="st-lib-top">
          <div className="st-lib-figs">
            <Readout value={vaultFolders.length} label="FOLDERS" />
            <Readout value={totalFiles.toLocaleString()} label="FILES" />
            <Readout value={fmtBytes(totalBytes)} label="ON DISK" />
          </div>
          <div className="st-lib-tools">
            <button type="button" className="st-btn blue" data-tour="vault-add" onClick={onAddVault}>Add a playlist</button>
            <button type="button" className="st-text-btn" data-tour="vault-watch" onClick={handleWatchFolder}>Watch a folder</button>
            {vaultFolders.some(f => f.playlist_count > 0) && (
              <button type="button" className="st-text-btn" data-tour="vault-sync-all" title="Sync all folders with linked playlists" onClick={syncAll}>Sync all</button>
            )}
            <button type="button" className="st-text-btn" data-tour="vault-dupes" title="Find duplicate files across folders" onClick={() => setDupModal(true)}>Find duplicates</button>
            <button type="button" className="st-text-btn" title="Refresh vault" onClick={refreshAll}>Refresh</button>
            <span className="st-tabs" title="Row size">
              {['sm', 'md', 'lg'].map(s => (
                <button key={s} type="button" className={'st-tab' + (gridScale === s ? ' on' : '')} onClick={() => setScale(s)}>{s.toUpperCase()}</button>
              ))}
            </span>
          </div>
        </div>
        {vaultFolders.length === 0 ? (
          <section className="st-blank" data-tour="vault-folders">
            <BlankSheet fig="00" />
            <div>
              <div className="st-blank-title">The library is empty.</div>
              <p className="st-blank-text">Add a playlist to keep in sync, or watch a folder you already have.</p>
            </div>
          </section>
        ) : (
          <table className={'st-index ' + gridScale} data-tour="vault-folders">
            <thead><tr><th>№</th><th>Folder</th><th className="num">Files</th><th>Size</th><th>Last sync</th><th>Playlist</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {vaultFolders.map((folder, i) => {
                const over = budgets[folder.path] && folder.size_bytes > budgets[folder.path];
                const thumbs = (folderMosaics[folder.path] || []).slice(0, 4);
                const linked = folder.playlist_count > 0 || folder.library_id;
                return (
                  <tr key={folder.path} className="st-index-row" style={{ animationDelay: Math.min(i, 14) * 25 + 'ms' }}
                    onClick={() => setSelectedFolder(folder.path)} tabIndex={0}
                    onKeyDown={e => { if (e.key === 'Enter') setSelectedFolder(folder.path); }}>
                    <td className="n">{i + 1}</td>
                    <td className="name">
                      <span className="st-index-name">{folder.name}</span>
                      <span className="st-index-path" title={folder.path}>{folder.path}</span>
                      {gridScale !== 'sm' && thumbs.length > 0 && (
                        <span className="st-index-thumbs" aria-hidden="true">{thumbs.map((t, k) => <img key={k} src={t} alt="" onError={e => { e.target.style.visibility = 'hidden'; }} />)}</span>
                      )}
                    </td>
                    <td className="num">{(folder.item_count || 0).toLocaleString()}</td>
                    <td className={'mono' + (over ? ' bad' : '')} title={over ? 'Over the ' + fmtBytes(budgets[folder.path]) + ' budget' : undefined}>
                      {fmtBytes(folder.size_bytes)}{budgets[folder.path] ? ' / ' + fmtBytes(budgets[folder.path]) : ''}
                    </td>
                    <td className="mono">
                      {folder.missing ? (
                        <span className="bad" title={MISSING_HINT}>Not found</span>
                      ) : folder.sync_failures > 0 ? (
                        <span className="bad" title="Open the folder to see the last sync's report">
                          {folder.sync_failures > 1 ? folder.sync_failures + ' syncs failed' : 'Last sync failed'}{folder.sync_retry_in > 0 ? ' · retry in ' + fmtWait(folder.sync_retry_in) : ''}
                        </span>
                      ) : folder.last_synced ? timeAgo(folder.last_synced) : folder.watched ? 'watched' : '—'}
                    </td>
                    <td className="mono">{folder.library_name || (linked ? 'linked' : '—')}</td>
                    <td className="acts">
                      {linked && <button type="button" className="st-icon-btn" title="Sync" onClick={e => { e.stopPropagation(); setSyncModal(folder); }}>↻</button>}
                      <button type="button" className="st-icon-btn" title="More" aria-haspopup="menu" data-tour={i === 0 ? 'vault-card-menu' : undefined} onClick={e => menu(e, folder)}>⋯</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        <VaultRootDialogs {...props} />
      </div>
    );
  }

  const size = files.reduce((n, f) => n + (f.size_bytes || 0), 0);
  return (
    <div className={'content active st-page st-folder' + (dragOver ? ' drag-over' : '')}
      onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
      <div className="st-folder-head">
        <div className="st-kicker" data-tour="vault-back">
          <button type="button" className="st-text-btn" onClick={() => setSelectedFolder(null)}>Library</button>
          <span>/ {canSync ? 'linked to a playlist' : 'a folder'}</span>
        </div>
        <h1 className="st-folder-name">{folderName}</h1>
        <div className="st-folder-path" title={selectedFolder}>{selectedFolder}</div>
        <Rule weight={2} />
        <div className="st-folder-figs">
          <Readout value={files.length.toLocaleString()} label="FILES" />
          <Readout value={fmtBytes(size)} label="ON DISK" />
          <Readout value={lastSynced ? timeAgo(lastSynced) : '—'} label="LAST SYNC" />
          {libEntry && <Readout value={libEntry.name} label="PLAYLIST" className="text" />}
          {canSync && (
            <button type="button" className="st-btn blue" data-tour="vault-sync" onClick={handleSync} disabled={!!syncingId}>{syncingId ? 'Syncing…' : '↻ Sync now'}</button>
          )}
        </div>
        <div className="st-folder-tools">
          {canSync && selectedFolderMeta && <button type="button" className="st-text-btn" data-tour="vault-sync-options" onClick={() => setSyncModal(selectedFolderMeta)}>Sync options</button>}
          {taggableCount > 0 && <button type="button" className="st-text-btn" data-tour="vault-retag" title="Album, track numbers and artists for the songs in this folder" onClick={() => setRetagOpen(true)}>♪ Re-tag</button>}
          {canSync && (
            <button type="button" className="st-text-btn" data-tour="vault-lengths" onClick={handleLengths}
              title={t(lengthsRun ? 'vault.folder.lengthsStopHint' : 'vault.folder.lengthsHint')}>
              {lengthsRun ? t('vault.folder.lengthsRunning', { done: lengthsRun.done, total: lengthsRun.total || '…' }) : t('vault.folder.lengths')}
            </button>
          )}
          {(songsWithoutLyrics > 0 || lyricsRun) && (
            <button type="button" className="st-text-btn" data-tour="vault-lyrics" onClick={handleLyrics}
              title={lyricsRun ? t('vault.folder.lyricsStopHint') : t('vault.folder.lyricsHint', { count: songsWithoutLyrics })}>
              {lyricsRun ? t('vault.folder.lyricsRunning', { done: lyricsRun.done, total: lyricsRun.total || '…' }) : t('vault.folder.lyrics')}
            </button>
          )}
          <button type="button" className="st-text-btn" data-tour="vault-open" onClick={() => handleOpenFolder(selectedFolder)}>Open in Explorer</button>
          <button type="button" className="st-text-btn" data-tour="vault-move" title="Move this folder somewhere else; its playlists, sync settings and history follow"
            onClick={() => pickMoveTarget(selectedFolderMeta || { path: selectedFolder, name: folderName })}>Move…</button>
          <button type="button" className="st-text-btn" onClick={() => loadFolder(selectedFolder)}>Refresh</button>
          <span className="st-tabs" data-tour="vault-view" role="radiogroup" aria-label="How files are shown">
            {['list', 'sm', 'md', 'lg'].map(s => (
              <button key={s} type="button" role="radio" aria-checked={vaultScale === s} className={'st-tab' + (vaultScale === s ? ' on' : '')}
                title={s === 'list' ? 'One line per file: name, type, size, date' : 'Grid, ' + { sm: 'small', md: 'medium', lg: 'large' }[s]}
                onClick={() => setScale(s)}>{s === 'list' ? 'List' : s.toUpperCase()}</button>
            ))}
          </span>
        </div>
      </div>

      {(libEntry || canSync || syncReport) && (
        <div className="st-report" data-tour="vault-report">
          <SectionHead n="§" title="Last sync" aside={lastSynced ? timeAgo(lastSynced) : 'never'} />
          {syncReport ? <SyncReport report={syncReport} onRetry={retrySyncItem} /> : null}
        </div>
      )}

      <div ref={filesBoxRef} className="vault-files-area st-files-area" onMouseDown={marquee.onMouseDown}>
        {!loading && files.length > 0 && (
          <div className="st-files-bar">
            <label className="st-find" data-tour="vault-tools">
              <span>Find</span>
              <input className="st-field" placeholder="Search this folder" value={vaultSearch} onChange={e => setVaultSearch(e.target.value)} />
              <span className="st-tabs" role="radiogroup" aria-label="Sort">
                {[['name', 'Name'], ['size', 'Size'], ['date', 'Date']].map(([v, t]) => (
                  <button key={v} type="button" role="radio" aria-checked={vaultSort === v} className={'st-tab' + (vaultSort === v ? ' on' : '')} onClick={() => setVaultSort(v)}>{t}</button>
                ))}
              </span>
            </label>
            <span className="st-files-play" data-tour="vault-random">
              <button type="button" className="st-btn ink" data-tour="vault-play-all" onClick={handlePlayAll} disabled={!shownFiles.length} title="Play every file shown here, in this order">▶ Play all {shownFiles.length}</button>
              <button type="button" className="st-text-btn" data-tour="vault-playlist" onClick={handleSavePlaylist}
                title={t('vault.folder.savePlaylistHint')}>{t('vault.folder.savePlaylist')}</button>
              <span className="st-stepper">
                <button type="button" aria-label="One fewer" onClick={() => setRandomizerCount(c => Math.max(1, (Number(c) || 1) - 1))}>−</button>
                <input type="number" inputMode="numeric" min={1} max={Math.max(1, files.length)} aria-label="How many files to pick" value={randomizerCount}
                  onFocus={e => e.target.select()}
                  onChange={e => setRandomizerCount(e.target.value === '' ? '' : Math.max(1, Math.min(Math.max(1, files.length), parseInt(e.target.value, 10) || 1)))}
                  onBlur={() => setRandomizerCount(c => Number(c) || 1)} onKeyDown={e => { if (e.key === 'Enter') handleRandomize(); }} />
                <button type="button" aria-label="One more" onClick={() => setRandomizerCount(c => Math.min(files.length || 99, (Number(c) || 0) + 1))}>+</button>
              </span>
              <button type="button" className="st-text-btn" onClick={handleRandomize}>Pick at random</button>
              {randomizedFiles && (<>
                <button type="button" className="st-text-btn" onClick={handlePlayRandom}>▶ Play {new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size} picked</button>
                <button type="button" className="st-text-btn" onClick={() => { setRandomizedFiles(null); setSelectedFiles(new Set()); setSelectionMode(false); }}>Forget</button>
              </>)}
              <button type="button" className={'st-text-btn' + (selectionMode ? ' on' : '')} data-tour="vault-select" onClick={() => { setSelectionMode(s => !s); setSelectedFiles(new Set()); }}>
                {selectionMode ? 'Done selecting' : 'Select'}
              </button>
            </span>
            {selectedFiles.size > 0 ? (
              <span className="st-selection">
                <b>{selectedFiles.size} selected</b>
                <button type="button" className="st-text-btn" onClick={() => setSelectedFiles(new Set(shownFiles.map(f => f.path)))}>All</button>
                <button type="button" className="st-text-btn" onClick={() => setSelectedFiles(new Set())}>None</button>
                <button type="button" className="st-text-btn" onClick={handlePlaySelected}>▶ Play</button>
                <button type="button" className="st-text-btn danger" onClick={() => setDeleteManyConfirm(true)}>Delete {selectedFiles.size}</button>
              </span>
            ) : <span className="st-hint">Drag over files · Ctrl+click · Shift+click a range</span>}
          </div>
        )}
        {loading ? <p className="st-note">Reading the folder…</p>
          : files.length === 0 ? (
            <div className="st-blank"><div><div className="st-blank-title">Nothing in this folder.</div><p className="st-blank-text">Download something to it, or sync its playlist.</p></div></div>
          ) : vaultScale === 'list' ? (
            <ol className="st-list st-file-list" data-tour="vault-files">
              {shownFiles.map((file, i) => (
                <li key={file.path} data-select-key={file.path} className={'st-file-row' + marks(file)} tabIndex={0}
                  onClick={e => onFileClick(e, file)} onKeyDown={e => { if (e.key === 'Enter') onFileClick(e, file); }}>
                  {showChecks ? <span className={'st-tick' + (selectedFiles.has(file.path) ? ' on' : '')} aria-hidden="true" /> : <span />}
                  <span className="st-list-n">{i + 1}</span>
                  <span className="st-cell small">
                    <MediaMark video={isVideoExt(file.ext)} small />
                    {fileThumbs && <img src={fileThumbUrl(file)} loading="lazy" decoding="async" draggable={false} alt="" onError={e => { e.target.style.display = 'none'; }} />}
                  </span>
                  <span className="st-list-t" title={file.name}>{stem(file.name)}</span>
                  <span className="st-list-m">{file.ext.toUpperCase()} · {fmtBytes(file.size_bytes)}{file.created ? ' · ' + fmtDate(file.created * 1000) : ''}<LyricsMark file={file} /></span>
                  <button type="button" className="st-icon-btn lib-menu" title="More" aria-haspopup="menu" onClick={e => fileMenu(e, file)}>⋯</button>
                </li>
              ))}
            </ol>
          ) : (
            <div className={'st-grid ' + vaultScale} data-tour="vault-files">
              {shownFiles.map((file, i) => (
                <div key={file.path} data-select-key={file.path} className={'st-grid-cell' + marks(file)} tabIndex={0}
                  onClick={e => onFileClick(e, file)} onKeyDown={e => { if (e.key === 'Enter') onFileClick(e, file); }}>
                  <span className="st-grid-n">{i + 1}</span>
                  {showChecks && <Dot on={selectedFiles.has(file.path)} className="st-grid-check" />}
                  <span className="st-cell">
                    <MediaMark video={isVideoExt(file.ext)} />
                    {fileThumbs && <img src={fileThumbUrl(file)} loading="lazy" decoding="async" draggable={false} alt="" onError={e => { e.target.style.display = 'none'; }} />}
                  </span>
                  <span className="st-grid-t" title={file.name}>{stem(file.name)}</span>
                  <span className="st-grid-m">{file.ext.toUpperCase()} · {fmtBytes(file.size_bytes)}<LyricsMark file={file} /></span>
                  <button type="button" className="st-icon-btn lib-menu" title="More" aria-haspopup="menu" onClick={e => fileMenu(e, file)}>⋯</button>
                </div>
              ))}
            </div>
          )}
        {marquee.overlay}
      </div>
      <VaultFolderDialogs {...props} />
      <VaultRootDialogs {...props} syncModal={null} moveModal={null} dropModal={null} cardMenuData={null} />
    </div>
  );
}
