// VAULT page — folder grid, folder view, file actions.
// The logic is useVaultPage (vault-logic.js); this file is Classic's view of it. A theme can
// register its own view of the Vault (gui/themes/slots.jsx, `pages: { vault: … }`).
'use strict';

import { fmtBytes, fmtDate, fmtWait, timeAgo } from '../lib/util.js';
import { language, t, tp } from '../lib/i18n.js';
import { failedHint, failedLine } from '../lib/downloads.js';
import { Ico } from '../components/icons.jsx';
import { ListBlock, Modal, Mascot } from '../components/common.jsx';
import { LyricsMark, MediaMark, SubfolderMark } from '../components/media-mark.jsx';
import { ShortFilesModal } from '../components/short-files.jsx';
import { ThumbImg } from '../components/thumb-img.jsx';
import {
  MASCOT_CHILLING, MASCOT_TIRED, MASCOT_FRUSTRATED, MASCOT_COMFY_SAFE,
} from '../lib/mascots.js';
import {
  LinkPlaylistModal, SyncPlaylistModal,
  RenameVaultModal, DuplicatesModal,
} from '../components/vault-modals.jsx';
import { MISSING_HINT, isVideoExt, mediaStreamUrl, useVaultPage } from './vault-logic.js';

// In-app preview: the file streamed by the server (seekable). The window plays fewer formats than
// the Vault lists (no AVI, FLV, WMV, AIFF…): then it says so and offers the user's own player
function MediaPreviewModal({ file, onClose, onOpenFile }) {
  const [problem, setProblem] = React.useState(null);   // 'cannotPlay' | 'soundOnly'
  const src = mediaStreamUrl(file.path);
  const isVideo = isVideoExt(file.ext);
  return (
    <Modal title={t('vault.file.previewTitle', { name: file.name.toUpperCase().slice(0, 40) })} onClose={onClose} footer={
      <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
    }>
      {problem === 'cannotPlay' ? null : isVideo ? (
        <video src={src} controls autoPlay onError={() => setProblem('cannotPlay')}
          onLoadedMetadata={e => { if (!e.currentTarget.videoWidth) setProblem('soundOnly'); }}
          style={{ width: '100%', maxHeight: 380, background: 'var(--media-bg)' }} />
      ) : (
        <audio src={src} controls autoPlay onError={() => setProblem('cannotPlay')} style={{ width: '100%' }} />
      )}
      {problem && (
        <div data-preview-note role="status" style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginTop: problem === 'cannotPlay' ? 0 : 12,
          fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)',
        }}>
          <span>{t('vault.file.' + problem)}</span>
          <button className="btn btn-primary btn-sm" style={{ flexShrink: 0 }}
            onClick={() => { onOpenFile(file.path); onClose(); }}>{t('vault.file.player')}</button>
        </div>
      )}
    </Modal>
  );
}

// Last sync of a folder: counts, then (on demand) what was added, what failed
// and why. Failed items with a link can be downloaded again from here.
export function SyncReport({ report, onRetry }) {
  const [open, setOpen] = React.useState(false);
  const added = report.added || [], failed = report.failed || [], filtered = report.filtered || [];
  const parts = [
    t('vault.report.new', { count: added.length }),
    t('vault.report.already', { count: report.archived || 0 }),
    filtered.length ? t('vault.report.skipped', { count: filtered.length }) : null,
    failed.length ? t('vault.report.failed', { count: failed.length }) : null,
  ].filter(Boolean);
  const status = report.status || '';
  const statusName = ['complete', 'error', 'failed', 'cancelled'].includes(status) ? t('vault.report.status.' + status) : status.toUpperCase();
  const mono = { fontFamily: 'var(--font-mono)', fontSize: 10.5 };
  const statusColor = report.status === 'complete' ? 'var(--success)' : report.status === 'failed' ? 'var(--danger)' : 'var(--t3)';
  return (
    <div style={{ padding: '8px 14px', borderTop: '1px solid var(--border)', ...mono }}>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', color: 'var(--t2)' }}>
        <span style={{ color: statusColor }}>{statusName}</span>
        <span>{parts.join(' · ')}</span>
        <span style={{ color: 'var(--t4)' }}>{timeAgo(report.finished_at)}</span>
        {(added.length || failed.length || filtered.length || report.error) ? (
          <span style={{ marginLeft: 'auto', cursor: 'pointer', color: 'var(--accent)' }} onClick={() => setOpen(o => !o)}>
            {open ? t('vault.report.hide') : t('vault.report.details')}
          </span>
        ) : null}
      </div>
      {open && (
        <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 260, overflowY: 'auto' }}>
          {report.error && <div style={{ color: 'var(--danger)' }}>{report.error}</div>}
          {failed.map((f, i) => (
            <div key={'f' + i} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span style={{ color: 'var(--danger)', minWidth: 52 }}>{t('vault.report.failedTag')}</span>
              <span style={{ flex: 1, minWidth: 0, color: 'var(--t2)' }} title={f.message}>
                {f.title ? <span style={{ color: 'var(--t1)' }}>{failedHint(f)} </span> : null}
                <span style={{ color: f.title ? 'var(--t4)' : undefined }}>{failedLine(f)}</span>
              </span>
              {f.url && <button className="btn btn-secondary btn-sm" style={{ padding: '2px 7px', fontSize: 9.5 }} onClick={() => onRetry(f.url)}>{t('vault.report.retry')}</button>}
            </div>
          ))}
          {added.map((title, i) => (
            <div key={'a' + i}><span style={{ color: 'var(--success)', display: 'inline-block', minWidth: 60 }}>{t('vault.report.newTag')}</span>{title}</div>
          ))}
          {filtered.map((title, i) => (
            <div key={'s' + i}><span style={{ color: 'var(--warn)', display: 'inline-block', minWidth: 60 }}>{t('vault.report.skippedTag')}</span>{title}</div>
          ))}
        </div>
      )}
    </div>
  );
}

// The Vault: its logic, drawn by the theme's view (Classic's unless the theme has one)
export function VaultPage({ View = ClassicVaultView, ...props }) {
  const vault = useVaultPage(props);
  return <View {...vault} />;
}

export function ClassicVaultView(v) {
  const {
    vaultFolders, selectedFolder, setSelectedFolder, onAddVault, budgets, folderMosaics, mosaicRef, gridScale, vaultScale,
    setScale, refreshAll, syncAll, cardMenuData, setCardMenuData, pickMoveTarget, handleWatchFolder, dragOver,
    handleDragOver, handleDragLeave, handleDrop, setSyncModal, setDupModal, folderName, selectedFolderMeta,
    libEntry, lastSynced, canSync, syncingId, handleSync, syncReport, retrySyncItem, taggableCount,
    songsWithoutLyrics, lyricsRun, handleLyrics, handleSavePlaylist, lengthsRun, handleLengths,
    setRetagOpen, files, shownFiles, fileBlocks, renderedFolders, loading, loadFolder, fileThumbs, fileThumbUrl, vaultSearch, setVaultSearch,
    vaultSort, setVaultSort, handleOpenFolder, setCtxMenu, randomizerCount, setRandomizerCount, randomizedFiles,
    setRandomizedFiles, handleRandomize, handlePlayAll, handlePlayRandom, filesBoxRef, marquee, onFileClick,
    selectedFiles, setSelectedFiles, selectionMode, setSelectionMode, showChecks, handlePlaySelected,
    setDeleteManyConfirm
  } = v;
  // ── ROOT VIEW — folder grid ──────────────────────────────────────────────────
  if (!selectedFolder) {
    return (
      <div
        className={'content active' + (dragOver ? ' drag-over' : '')}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <div className="vhead">
          <div>
            <div className="vlabel">{'メディアボールト / ' + t('vault.label')}</div>
            <div className="vtitle">{t('vault.rootTitle') + ' '}<span className="c">{t('vault.browser')}</span></div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <div className="pills" style={{ marginBottom: 0 }}>
              {['sm','md','lg'].map(s => (
                <div key={s} className={'pill' + (gridScale === s ? ' active' : '')}
                  onClick={() => setScale(s)}>
                  {t('vault.scale.' + s)}
                </div>
              ))}
            </div>
            <button className="btn btn-secondary btn-sm" onClick={refreshAll} title={t('vault.root.refreshHint')}>{t('vault.root.refresh')}</button>
            {vaultFolders.some(f => f.playlist_count > 0) && (
              <button className="btn btn-secondary btn-sm" title={t('vault.root.syncAllHint')}
                onClick={syncAll} data-tour="vault-sync-all">{t('vault.root.syncAll')}</button>
            )}
            <button className="btn btn-secondary btn-sm" data-tour="vault-dupes" onClick={() => setDupModal(true)} title={t('vault.root.dupesHint')}>{t('vault.root.dupes')}</button>
            <button className="btn btn-secondary btn-sm" data-tour="vault-watch" onClick={handleWatchFolder}>
              <Ico name="folder" />{' ' + t('vault.root.watch')}
            </button>
            <button className="btn btn-primary btn-sm" data-tour="vault-add" onClick={onAddVault}>{t('vault.root.addPlaylist')}</button>
          </div>
        </div>

        {vaultFolders.length === 0 ? (
          <div className="empty-state" data-tour="vault-folders">
            <Mascot src={MASCOT_COMFY_SAFE || MASCOT_CHILLING} className="empty-mascot" wrapClass="empty-mascot-wrap" />
            <div className="empty-title">{t('vault.root.empty')}</div>
            <div className="empty-sub" onClick={onAddVault}>{t('vault.root.emptySub')}</div>
          </div>
        ) : (
          <div className="vault-folder-grid" data-tour="vault-folders" style={{ '--vault-card-width': gridScale === 'sm' ? '160px' : gridScale === 'lg' ? '280px' : '200px' }}>
            {renderedFolders.map((folder, folderIdx) => {
              const thumbs = folderMosaics[folder.path] || [];
              const showMosaic = thumbs.length > 0;
              return (
                <div key={folder.path} ref={mosaicRef(folder.path)} className="vault-folder-card" onClick={() => setSelectedFolder(folder.path)}>
                  {/* Thumbnail mosaic or folder icon */}
                  {showMosaic ? (
                    thumbs.length === 1 ? (
                      <ThumbImg src={thumbs[0]} style={{ width: '100%', flex: 1, minHeight: 0, objectFit: 'cover', display: 'block' }} />
                    ) : (
                      <div className="vfc-mosaic">
                        {[0,1,2,3].map((i) => {
                          const t = thumbs[i] || null;
                          return t
                            ? <ThumbImg key={i} src={t} className="vfc-mosaic-cell" />
                            : <div key={i} className="vfc-mosaic-ph" />;
                        })}
                      </div>
                    )
                  ) : (
                    <div className="vfc-icon">
                      <svg className="vfc-icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.2" width="48" height="48">
                        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
                      </svg>
                    </div>
                  )}

                  {/* Three-dot menu button */}
                  <div className="vfc-menu-btn" data-tour={folderIdx === 0 ? 'vault-card-menu' : undefined} onClick={e => {
                    e.stopPropagation();
                    if (cardMenuData && cardMenuData.folder.path === folder.path) {
                      setCardMenuData(null);
                      return;
                    }
                    const rect = e.currentTarget.getBoundingClientRect();
                    setCardMenuData({ folder, top: rect.bottom + 4, right: window.innerWidth - rect.right });
                  }}>⋮</div>

                  {/* Quick sync button — only shows when folder has a linked playlist */}
                  {(folder.playlist_count > 0 || folder.library_id) && (
                    <div className="vfc-sync-btn" title={t('vault.card.sync')} onClick={e => { e.stopPropagation(); setSyncModal(folder); }}>↻</div>
                  )}

                  {folder.watched && <span className="vfc-watched-badge">{t('vault.card.watched')}</span>}
                  {budgets[folder.path] && folder.size_bytes > budgets[folder.path] && (
                    <span className="vfc-watched-badge" style={{ background: 'var(--danger)', color: 'var(--on-accent)', top: 6, left: 6, right: 'auto' }} title={t('vault.card.overBudgetHint', { budget: fmtBytes(budgets[folder.path]) })}>
                      {t('vault.card.overBudget')}
                    </span>
                  )}
                  <div className="vfc-bottom">
                    <div className="vfc-name">{folder.name}</div>
                    <div className="vfc-meta-text">
                      {tp('vault.card.media', { count: folder.item_count || 0, size: fmtBytes(folder.size_bytes) })}
                      {budgets[folder.path] ? ' / ' + fmtBytes(budgets[folder.path]) : ''}
                    </div>
                    {folder.library_name && (
                      <div className="vfc-lib-tag"><Ico name="sync" size={9} />{folder.library_name}</div>
                    )}
                    {folder.last_synced && (
                      <div className="vfc-synced">{tp('vault.card.synced', { when: timeAgo(folder.last_synced) })}</div>
                    )}
                    {folder.missing && (
                      <div className="vfc-sync-failed" title={MISSING_HINT}>{t('vault.card.missing')}</div>
                    )}
                    {folder.sync_failures > 0 && (
                      <div className="vfc-sync-failed" title={t('vault.card.failuresHint')}>
                        ⚠ {t('vault.card.failures', { count: folder.sync_failures })}
                        {folder.sync_retry_in > 0 ? t('vault.card.retryIn', { wait: fmtWait(folder.sync_retry_in) }) : ''}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <VaultRootDialogs {...v} />
      </div>
    );
  }

  // ── FOLDER VIEW ──────────────────────────────────────────────────────────────
  const fileMarks = (file) => {
    const picked = selectedFiles.has(file.path);
    const rand = randomizedFiles && randomizedFiles.some(f => f.path === file.path);
    return (rand && !picked ? ' rand-selected' : '') + (picked ? ' file-selected' : '');
  };
  // Render functions, not components: a component made here would be a new
  // type each render, and every thumbnail would load again while dragging
  const fileThumb = (file, small) => (
    <div className={'lib-thumb' + (small ? ' small' : '')}>
      <MediaMark video={isVideoExt(file.ext)} small={small} />
      {fileThumbs && (
        <ThumbImg src={fileThumbUrl(file)}
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', zIndex: 1 }} />
      )}
      {!small && (
        <div className={'lib-fmt ' + (isVideoExt(file.ext) ? 'video' : 'audio')} style={{ position: 'absolute', top: 6, left: 6, zIndex: 2, margin: 0 }}>
          {file.ext.toUpperCase()}
        </div>
      )}
      {showChecks && (
        <div className={'lib-check' + (selectedFiles.has(file.path) ? ' on' : '')}>{selectedFiles.has(file.path) && '✓'}</div>
      )}
    </div>
  );
  // Everything a file card reads: a block of cards is drawn again only when one changes
  const cardDeps = [selectedFiles, randomizedFiles, fileThumbs, showChecks, selectionMode, shownFiles, vaultScale, language()];
  const fileMenu = (file) => (
    <div className="lib-menu" onClick={(e) => {
      e.stopPropagation();
      const rect = e.currentTarget.getBoundingClientRect();
      setCtxMenu({ file, x: rect.right, y: rect.bottom });
    }}>
      <Ico name="dots" />
    </div>
  );


  return (
    <div
      className={'content active' + (dragOver ? ' drag-over' : '')}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <div className="vhead">
        <div>
          <div className="vlabel">{'メディアボールト / ' + t('vault.label')}</div>
          <div className="vtitle">{t('vault.title') + ' '}<span className="c">{folderName.toUpperCase().slice(0, 16)}</span></div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div className="pills" style={{ marginBottom: 0 }} data-tour="vault-view">
            {['list','sm','md','lg'].map(s => (
              <div key={s} className={'pill' + (vaultScale === s ? ' active' : '')}
                title={s === 'list' ? t('vault.scale.listHint') : t('vault.scale.cardsHint', { size: t('vault.scale.' + { sm: 'small', md: 'medium', lg: 'large' }[s]) })}
                onClick={() => setScale(s)}>
                {t('vault.scale.' + s)}
              </div>
            ))}
          </div>
          {canSync && (
            <button className="btn btn-amber btn-sm" data-tour="vault-sync" onClick={handleSync} disabled={!!syncingId}>
              {syncingId ? t('vault.folder.syncing') : (<><Ico name="sync" />{' ' + t('vault.folder.syncNow')}</>)}
            </button>
          )}
          {canSync && selectedFolderMeta && (
            <button className="btn btn-secondary btn-sm" title={t('vault.folder.syncOptionsHint')} data-tour="vault-sync-options"
              onClick={() => setSyncModal(selectedFolderMeta)}>{t('vault.folder.syncOptions')}</button>
          )}
          {taggableCount > 0 && (
            <button className="btn btn-secondary btn-sm" data-tour="vault-retag" onClick={() => setRetagOpen(true)}
              title={t('vault.folder.retagHint')}>{t('vault.folder.retag')}</button>
          )}
          {canSync && (
            <button className="btn btn-secondary btn-sm" data-tour="vault-lengths" onClick={handleLengths}
              title={t(lengthsRun ? 'vault.folder.lengthsStopHint' : 'vault.folder.lengthsHint')}>
              {lengthsRun ? t('vault.folder.lengthsRunning', { done: lengthsRun.done, total: lengthsRun.total || '…' }) : t('vault.folder.lengths')}
            </button>
          )}
          {(songsWithoutLyrics > 0 || lyricsRun) && (
            <button className="btn btn-secondary btn-sm" data-tour="vault-lyrics" onClick={handleLyrics}
              title={lyricsRun ? t('vault.folder.lyricsStopHint') : t('vault.folder.lyricsHint', { count: songsWithoutLyrics })}>
              {lyricsRun ? t('vault.folder.lyricsRunning', { done: lyricsRun.done, total: lyricsRun.total || '…' }) : t('vault.folder.lyrics')}
            </button>
          )}
          <button className="btn btn-secondary btn-sm" onClick={() => loadFolder(selectedFolder)}>{t('vault.folder.refresh')}</button>
          <button className="btn btn-secondary btn-sm" data-tour="vault-open" onClick={() => handleOpenFolder(selectedFolder)}>
            {t('vault.folder.open')}
          </button>
          <button className="btn btn-secondary btn-sm" data-tour="vault-move"
            title={t('vault.folder.moveHint')}
            onClick={() => pickMoveTarget(selectedFolderMeta || { path: selectedFolder, name: folderName })}>
            {t('vault.folder.move')}
          </button>
        </div>
      </div>

      {/* BREADCRUMB */}
      <div className="vault-breadcrumb" data-tour="vault-back">
        <span className="vbc-root" onClick={() => setSelectedFolder(null)}>{t('vault.folder.root')}</span>
        <span className="vbc-sep">›</span>
        <span className="vbc-current">{folderName.toUpperCase()}</span>
      </div>

      {(libEntry || canSync || syncReport) && (
        <div className="panel" style={{ marginBottom: 16 }} data-tour="vault-report">
          <div className="ph">
            <span className="ptag cyan">{t('vault.folder.syncedTag')}</span>
            <span className="ptitle">{libEntry ? libEntry.name : folderName}</span>
            <span className="psub">
              {lastSynced ? t('vault.folder.lastSync', { when: timeAgo(lastSynced) }) : t('vault.folder.neverSynced')}
            </span>
          </div>
          {syncReport && <SyncReport report={syncReport} onRetry={retrySyncItem} />}
        </div>
      )}

      {/* The toolbar's empty space and the room below the files start a selection rectangle too */}
      <div ref={filesBoxRef} className="vault-files-area" onMouseDown={marquee.onMouseDown}>
      {!loading && files.length > 0 && (
        <>
          <div className="vault-lib-controls" data-tour="vault-tools">
            <div className="vault-lib-search-wrap">
              <span className="vault-lib-search-icon"><Ico name="signal" size={12} /></span>
              <input
                className="vault-lib-search"
                placeholder={t('vault.folder.search') + ' — ライブラリを検索'}
                value={vaultSearch}
                onChange={e => setVaultSearch(e.target.value)}
              />
            </div>
            <select className="vault-lib-sort" value={vaultSort} onChange={e => setVaultSort(e.target.value)}>
              <option value="name">{t('vault.folder.sortName')}</option>
              <option value="size">{t('vault.folder.sortSize')}</option>
              <option value="date">{t('vault.folder.sortDate')}</option>
            </select>
          </div>
          <div className="vault-lib-count">{t('vault.folder.total')}<span>{tp('vault.folder.items', { count: shownFiles.length })}</span></div>
          <div className="randomizer-bar" data-tour="vault-random">
            <span className="opts-label">{t('vault.folder.randomize')}</span>
            <div className="rand-stepper">
              <button className="rand-step-btn" onClick={() => setRandomizerCount(c => Math.max(1, (Number(c) || 1) - 1))}>−</button>
              {/* Type a number too: stepping to 150 one click at a time was no fun */}
              <input className="rand-step-val" type="number" inputMode="numeric" min={1} max={Math.max(1, files.length)}
                aria-label={t('vault.folder.howMany')} value={randomizerCount}
                onFocus={e => e.target.select()}
                onChange={e => setRandomizerCount(e.target.value === '' ? ''
                  : Math.max(1, Math.min(Math.max(1, files.length), parseInt(e.target.value, 10) || 1)))}
                onBlur={() => setRandomizerCount(c => Number(c) || 1)}
                onKeyDown={e => { if (e.key === 'Enter') handleRandomize(); }} />
              <button className="rand-step-btn" onClick={() => setRandomizerCount(c => Math.min(files.length || 99, (Number(c) || 0) + 1))}>+</button>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={handleRandomize}>{t('vault.folder.pick')}</button>
            <button className="btn btn-primary btn-sm" data-tour="vault-play-all" onClick={handlePlayAll}
              disabled={!shownFiles.length} title={t('vault.folder.playAllHint')}>
              {tp('vault.folder.playAll', { count: shownFiles.length })}
            </button>
            <button className="btn btn-secondary btn-sm" data-tour="vault-playlist" onClick={handleSavePlaylist}
              title={t('vault.folder.savePlaylistHint')}>{t('vault.folder.savePlaylist')}</button>
            {randomizedFiles && (
              <>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--accent)' }}>
                  {tp('vault.folder.picked', { count: new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size })}
                </span>
                <button className="btn btn-primary btn-sm" onClick={handlePlayRandom}>
                  {tp('vault.folder.play', { count: new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size })}
                </button>
                <button className="btn btn-secondary btn-sm" onClick={() => { setRandomizedFiles(null); setSelectedFiles(new Set()); setSelectionMode(false); }}>✕</button>
              </>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, paddingBottom: 4 }}>
            <button className={'btn btn-sm ' + (selectionMode ? 'btn-primary' : 'btn-secondary')} data-tour="vault-select"
              onClick={() => { setSelectionMode(s => !s); setSelectedFiles(new Set()); }}>
              {selectionMode ? t('vault.folder.exitSelect') : t('vault.folder.select')}
            </button>
            {selectedFiles.size > 0 ? (
              <>
                <span className="vault-sel-count">{tp('vault.folder.selectedCount', { count: selectedFiles.size })}</span>
                <button className="btn btn-secondary btn-sm" onClick={() => setSelectedFiles(new Set(shownFiles.map(f => f.path)))}>{t('vault.folder.all')}</button>
                <button className="btn btn-secondary btn-sm" onClick={() => setSelectedFiles(new Set())}>{t('vault.folder.none')}</button>
                <button className="btn btn-primary btn-sm" onClick={handlePlaySelected}>{tp('vault.folder.play', { count: selectedFiles.size })}</button>
                <button className="btn btn-danger btn-sm" onClick={() => setDeleteManyConfirm(true)}>{tp('vault.folder.delete', { count: selectedFiles.size })}</button>
              </>
            ) : (
              <span className="vault-sel-hint">{t('vault.folder.selectHint')}</span>
            )}
          </div>
        </>
      )}

      {loading ? (
        <div className="empty-state">
          <Mascot src={MASCOT_CHILLING} className="empty-mascot" wrapClass="empty-mascot-wrap" />
          <div className="empty-title">{t('vault.folder.loading')}</div>
        </div>
      ) : files.length === 0 ? (
        <div className="empty-state">
          <Mascot src={MASCOT_TIRED} className="empty-mascot" wrapClass="empty-mascot-wrap" />
          <div className="empty-title">{t('vault.folder.empty')}</div>
          <div className="empty-sub">{t('vault.folder.emptySub')}</div>
        </div>
      ) : (
        <div className="vault-files" data-tour="vault-files">
          {vaultScale === 'list' ? (
            <div className="lib-list">
              {fileBlocks.map((block, i) => <ListBlock key={i} items={block} deps={cardDeps} render={file => (
                <div key={file.path} data-select-key={file.path}
                  className={'lib-row' + fileMarks(file)} onClick={e => onFileClick(e, file)}>
                  {fileThumb(file, true)}
                  <div className="lib-row-name" title={file.name}><span>{file.name.replace(/\.[^.]+$/, '')}</span><SubfolderMark file={file} /></div>
                  <span className={'lib-row-fmt ' + (isVideoExt(file.ext) ? 'video' : 'audio')}>{file.ext.toUpperCase()}<LyricsMark file={file} /></span>
                  <span className="lib-row-size">{fmtBytes(file.size_bytes)}</span>
                  <span className="lib-row-date">{file.created ? fmtDate(file.created * 1000) : ''}</span>
                  {fileMenu(file)}
                </div>
              )} />)}
            </div>
          ) : (
            <div className="lib-grid" style={{
              '--lib-card-min': vaultScale === 'sm' ? '130px' : vaultScale === 'lg' ? '240px' : '175px',
              '--lib-thumb-h': vaultScale === 'sm' ? '72px' : vaultScale === 'lg' ? '135px' : '100px',
            }}>
              {fileBlocks.map((block, i) => <ListBlock key={i} items={block} deps={cardDeps} render={file => (
                <div key={file.path} data-select-key={file.path}
                  className={'lib-card' + fileMarks(file)} onClick={e => onFileClick(e, file)}>
                  {fileThumb(file)}
                  <div className="lib-body">
                    <div className="lib-title">{file.name.replace(/\.[^.]+$/, '')}</div>
                    <SubfolderMark file={file} />
                    <div className="lib-meta">{fmtBytes(file.size_bytes)}<LyricsMark file={file} /></div>
                    {file.created && (
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--t4)', marginTop: 2 }}>{fmtDate(file.created * 1000)}</div>
                    )}
                  </div>
                  {fileMenu(file)}
                </div>
              )} />)}
            </div>
          )}
        </div>
      )}
      {marquee.overlay}
      </div>

      <VaultFolderDialogs {...v} />
    </div>
  );
}

// CONFIRM DELETE for one file: from the open folder, or a cleanup candidate of the folder's stats
function DeleteFileDialog({ deleteConfirm, setDeleteConfirm, confirmDelete }) {
  return (
    <Modal title={t('vault.delete.title')} onClose={() => setDeleteConfirm(null)}
      footer={
        <>
          <button className="btn btn-secondary btn-sm" onClick={() => setDeleteConfirm(null)}>{t('common.cancel')}</button>
          <button className="btn btn-danger btn-sm" onClick={confirmDelete}>{t('vault.delete.go')}</button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
        <Mascot src={MASCOT_FRUSTRATED} className="error-mascot" wrapClass="error-mascot" style={{ width: 80 }} />
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', textAlign: 'center' }}>
          {tp('vault.delete.ask', { name: <span key="name" style={{ color: 'var(--danger)' }}>{deleteConfirm.name}</span> })}<br />
          <span style={{ color: 'var(--t4)', fontSize: 10.5 }}>{t('vault.delete.undone')}</span>
        </div>
      </div>
    </Modal>
  );
}

// The Classic view's dialogs and menus, shared with a theme's own view of the Vault (they only draw what
// the hook returns): the folder grid's, and an open folder's
export function VaultRootDialogs(v) {
  const {
    showNotif, onAddVault, onRefreshVault, isDownloading, onSyncStart, budgets, cardMenuData, setCardMenuData,
    cardMenuRef, openFolderStats, generateArchive, handleVaultRemove, handleVaultRename, pickMoveTarget,
    handleWatchFolder, confirmWatchFolder, watchArchivePrompt, setWatchArchivePrompt, dropModal, setDropModal,
    linkPlModal, setLinkPlModal, syncModal, setSyncModal, renameModal, setRenameModal, dupModal, setDupModal,
    folderStatsModal, setFolderStatsModal, folderStatsData, budgetInput, setBudgetInput, handleSetBudget,
    cleanupData, loadCleanupCandidates, deleteCleanupCandidate, handleOpenFolder, deleteConfirm
  } = v;
  return (
    <>
      {/* Fixed-position folder card menu (renders above overflow:hidden) */}
      {cardMenuData && (
        <div
          className="vfc-menu-popup"
          ref={cardMenuRef}
          style={{ top: cardMenuData.top, right: cardMenuData.right }}
          onClick={e => e.stopPropagation()}
        >
          <div className="vfc-menu-item" onClick={() => openFolderStats(cardMenuData.folder)}>{t('vault.menu.stats')}</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setLinkPlModal(cardMenuData.folder); }}>{t('vault.menu.link')}</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setSyncModal(cardMenuData.folder); }}>{t('vault.menu.sync')}</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); handleOpenFolder(cardMenuData.folder.path); }}>{t('vault.menu.open')}</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setRenameModal({ folder: cardMenuData.folder, name: cardMenuData.folder.name }); }}>{t('vault.menu.rename')}</div>
          <div className="vfc-menu-item" onClick={() => pickMoveTarget(cardMenuData.folder)}
            title={t('vault.menu.moveHint')}>{t('vault.menu.move')}</div>
          <div className="vfc-menu-item" onClick={() => generateArchive(cardMenuData.folder)}>{t('vault.menu.archive')}</div>
          <div className="vfc-menu-item danger" onClick={() => handleVaultRemove(cardMenuData.folder)}>{t('vault.menu.remove')}</div>
        </div>
      )}

      {dropModal && (
        <Modal title={t('vault.drop.title')} onClose={() => setDropModal(null)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setDropModal(null)}>{t('common.cancel')}</button>
              <button className="btn btn-secondary btn-sm" onClick={() => { setDropModal(null); handleWatchFolder(); }}>{t('vault.drop.watch')}</button>
              <button className="btn btn-primary btn-sm" onClick={() => { setDropModal(null); onAddVault && onAddVault(); }}>{t('vault.drop.link')}</button>
            </>
          }
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', textAlign: 'center', lineHeight: 2 }}>
            {t('vault.drop.dropped')}<span style={{ color: 'var(--accent)' }}>{dropModal.name}</span><br />
            <span style={{ color: 'var(--t4)', fontSize: 10.5 }}>{t('vault.drop.ask')}</span>
          </div>
        </Modal>
      )}

      {linkPlModal && <LinkPlaylistModal folder={linkPlModal} onClose={() => setLinkPlModal(null)} showNotif={showNotif} />}

      {dupModal && <DuplicatesModal onClose={() => setDupModal(false)} showNotif={showNotif} onRefreshVault={onRefreshVault} />}

      {syncModal && <SyncPlaylistModal folder={syncModal} onClose={() => setSyncModal(null)} showNotif={showNotif} onRefreshVault={onRefreshVault} isDownloading={isDownloading} onSyncStart={onSyncStart} />}
      <MoveDialog {...v} />

      {renameModal && (
        <RenameVaultModal
          folder={renameModal.folder}
          initialName={renameModal.name}
          onClose={() => setRenameModal(null)}
          onSave={(name) => handleVaultRename(renameModal.folder, name)}
        />
      )}

      {watchArchivePrompt && (
        <Modal title={t('vault.watch.title')} onClose={() => setWatchArchivePrompt(null)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setWatchArchivePrompt(null)}>{t('common.cancel')}</button>
              <button className="btn btn-secondary btn-sm" onClick={() => confirmWatchFolder(watchArchivePrompt.path, false)}>{t('vault.watch.noArchive')}</button>
              <button className="btn btn-primary btn-sm" onClick={() => confirmWatchFolder(watchArchivePrompt.path, true)}>{t('vault.watch.yes')}</button>
            </>
          }
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', lineHeight: 2 }}>
            <div style={{ color: 'var(--accent)', marginBottom: 6 }}>{watchArchivePrompt.path}</div>
            <div>{tp('vault.watch.ask', { file: <span key="file" style={{ color: 'var(--accent-2)' }}>{'mellow_archive.txt'}</span> })}</div>
            <div style={{ color: 'var(--t4)', fontSize: 10.5, marginTop: 4 }}>
              {t('vault.watch.why')}<br />
              {t('vault.watch.why2')}
            </div>
          </div>
        </Modal>
      )}

      {folderStatsModal && (
        <Modal title={t('vault.stats.title', { name: folderStatsModal.name.toUpperCase() })} onClose={() => { if (!deleteConfirm) setFolderStatsModal(null); }}>
          {!folderStatsData ? (
            <div style={{ padding: 24, textAlign: 'center', color: 'var(--t3)', fontFamily: 'var(--font-mono)', fontSize: 11 }}>{t('vault.stats.loading')}</div>
          ) : folderStatsData.error ? (
            <div style={{ padding: 24, color: 'var(--danger)', fontFamily: 'var(--font-mono)', fontSize: 11 }}>{folderStatsData.error}</div>
          ) : (
            <div style={{ padding: '8px 0', fontFamily: 'var(--font-mono)', fontSize: 11 }}>
              {(() => {
                const s = folderStatsData;
                const rows = [
                  [t('vault.stats.path'), s.path],
                  [t('vault.stats.media'), t('vault.stats.mediaValue', { count: s.media_count || 0, audio: s.audio_count || 0, video: s.video_count || 0 })],
                  [t('vault.stats.total'), fmtBytes(s.total_size_bytes)],
                  [t('vault.stats.average'), fmtBytes(s.avg_size_bytes)],
                  [t('vault.stats.playlists'), t('vault.stats.playlistsValue', { count: s.linked_playlists || 0 })],
                  [t('vault.stats.formats'), Object.entries(s.formats || {}).sort((a,b)=>b[1]-a[1]).map(([ext,n])=>ext.toUpperCase()+'('+n+')').join('  ')],
                  [t('vault.stats.largest'), s.largest_file ? s.largest_file.name + '  · ' + fmtBytes(s.largest_file.size) : '—'],
                  [t('vault.stats.smallest'), s.smallest_file ? s.smallest_file.name + '  · ' + fmtBytes(s.smallest_file.size) : '—'],
                  [t('vault.stats.newest'), s.newest_file ? s.newest_file.name + '  · ' + timeAgo(s.newest_file.ts * 1000) : '—'],
                  [t('vault.stats.oldest'), s.oldest_file ? s.oldest_file.name + '  · ' + timeAgo(s.oldest_file.ts * 1000) : '—'],
                ];
                return rows.map(([label, val]) => (
                  <div key={label} style={{ display: 'flex', gap: 12, padding: '5px 0', borderBottom: '1px solid var(--border)' }}>
                    <span style={{ color: 'var(--t3)', minWidth: 120, flexShrink: 0 }}>{label}</span>
                    <span style={{ color: 'var(--accent)', wordBreak: 'break-all', fontSize: 11 }}>{val || '—'}</span>
                  </div>
                ));
              })()}
              {/* STORAGE BUDGET */}
              <div style={{ marginTop: 14, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
                <div style={{ color: 'var(--accent-2)', fontSize: 10.5, letterSpacing: '0.1em', marginBottom: 6 }}>{t('vault.stats.budget')}</div>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                  <input
                    className="inp-sm" type="number" min="0" step="0.5" style={{ width: 90 }}
                    placeholder={t('vault.stats.gb')} value={budgetInput}
                    onChange={e => setBudgetInput(e.target.value)}
                  />
                  <span style={{ color: 'var(--t4)', fontSize: 10.5 }}>{t('vault.stats.gb')}</span>
                  <button className="btn btn-primary btn-sm" onClick={() => handleSetBudget(folderStatsModal.path, budgetInput)}>{t('vault.stats.set')}</button>
                  {budgets[folderStatsModal.path] && (
                    <button className="btn btn-secondary btn-sm" onClick={() => { setBudgetInput(''); handleSetBudget(folderStatsModal.path, null); }}>{t('vault.stats.clear')}</button>
                  )}
                </div>
                {budgets[folderStatsModal.path] && folderStatsData.total_size_bytes > budgets[folderStatsModal.path] && (
                  <div style={{ marginTop: 8 }}>
                    <div style={{ color: 'var(--danger)', fontSize: 11 }}>
                      {tp('vault.stats.over', { size: fmtBytes(folderStatsData.total_size_bytes - budgets[folderStatsModal.path]) })}
                    </div>
                    <button className="btn btn-secondary btn-sm" style={{ marginTop: 6 }}
                      onClick={() => loadCleanupCandidates(folderStatsModal.path)}>
                      {t('vault.stats.candidates')}
                    </button>
                  </div>
                )}
                {cleanupData === 'loading' && (
                  <div style={{ color: 'var(--t4)', fontSize: 10.5, marginTop: 6 }}>{t('vault.stats.scanning')}</div>
                )}
                {cleanupData && cleanupData !== 'loading' && (cleanupData.candidates || []).length > 0 && (
                  <div style={{ maxHeight: 140, overflow: 'auto', marginTop: 8 }}>
                    <div style={{ color: 'var(--t3)', fontSize: 10.5, marginBottom: 4 }}>
                      {tp('vault.stats.toFree', { size: fmtBytes(cleanupData.over_bytes) })}
                    </div>
                    {cleanupData.candidates.map(f => (
                      <div key={f.path} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 10.5, padding: '2px 0', borderBottom: '1px solid var(--border)' }}>
                        <span style={{ flex: 1, color: 'var(--t2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.name}</span>
                        <span style={{ color: 'var(--t4)', flexShrink: 0 }}>{fmtBytes(f.size)} · {fmtDate(f.mtime * 1000)}</span>
                        <button className="btn btn-danger btn-sm" style={{ padding: '1px 6px', fontSize: 9.5, flexShrink: 0 }}
                          onClick={() => deleteCleanupCandidate(f)}>✕</button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
                <button className="btn btn-secondary btn-sm" onClick={() => { setFolderStatsModal(null); handleOpenFolder(folderStatsModal.path); }}>{t('vault.stats.open')}</button>
              </div>
            </div>
          )}
        </Modal>
      )}

      {deleteConfirm && folderStatsModal && <DeleteFileDialog {...v} />}
    </>
  );
}

export function VaultFolderDialogs(v) {
  const {
    shortFound, setShortFound, fetchShortFiles,
    selectedFolder, showNotif, onRefreshVault, isDownloading, onSyncStart, dropModal, setDropModal, syncModal,
    setSyncModal, canSync, taggableCount, retagOpen, setRetagOpen, retagging, handleRetag,
    handleOpenFile, handleOpenFolder, handleDeleteFile, deleteConfirm, ctxMenu,
    setCtxMenu, ctxMenuRef, previewFile, setPreviewFile, selectedFiles, deleteManyConfirm, setDeleteManyConfirm,
    handleDeleteSelected, folderStatsModal
  } = v;
  // A word the RE-TAG dialog puts in bold (or italics) inside its sentence
  const retagWord = (key, Tag = 'b') => <Tag key={key}>{t('vault.retag.' + key + 'Word')}</Tag>;
  return (
    <>
      {ctxMenu && (
        <div className="ctx-menu" ref={ctxMenuRef} style={{ left: ctxMenu.x, top: ctxMenu.y }} onClick={e => e.stopPropagation()}>
          <div className="ctx-item" onClick={() => { setPreviewFile(ctxMenu.file); setCtxMenu(null); }}>
            <Ico name="play" />{' ' + t('vault.file.preview')}
          </div>
          <div className="ctx-item" onClick={() => { handleOpenFile(ctxMenu.file.path); setCtxMenu(null); }}>
            <Ico name="external" />{' ' + t('vault.file.player')}
          </div>
          <div className="ctx-item" onClick={() => { handleOpenFolder(ctxMenu.file.path); setCtxMenu(null); }}>
            <Ico name="folder" />{' ' + t('vault.file.explorer')}
          </div>
          <div className="ctx-item danger" onClick={() => handleDeleteFile(ctxMenu.file)}>
            <Ico name="trash" />{' ' + t('vault.file.delete')}
          </div>
        </div>
      )}

      {shortFound && shortFound.folder === selectedFolder && (
        <ShortFilesModal found={shortFound} onFetch={fetchShortFiles} onClose={() => setShortFound(null)} />
      )}

      {retagOpen && (
        <Modal title={t('vault.retag.title')} onClose={() => !retagging && setRetagOpen(false)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setRetagOpen(false)} disabled={retagging}>{t('common.cancel')}</button>
              <button className="btn btn-primary btn-sm" data-tour="vault-retag-go" onClick={handleRetag} disabled={retagging}>
                {retagging ? t('vault.retag.tagging') : t('vault.retag.go', { count: taggableCount })}
              </button>
            </>
          }
        >
          <div className="retag-info">
            <p>{tp('vault.retag.intro', { count: taggableCount, s: taggableCount === 1 ? '' : 's' })}</p>
            <ul>
              <li>{tp('vault.retag.album', {
                album: retagWord('album'),
                source: canSync ? t('vault.retag.fromPlaylist') : t('vault.retag.fromFolder'),
                albumArtist: retagWord('albumArtist'),
              })}</li>
              {canSync && <li>{tp('vault.retag.track', { track: retagWord('track'), now: retagWord('now', 'i') })}</li>}
              <li>{tp('vault.retag.artist', { artist: retagWord('artist') })}</li>
            </ul>
            <p className="retag-note">{t('vault.retag.note')}</p>
          </div>
        </Modal>
      )}

      {deleteConfirm && !folderStatsModal && <DeleteFileDialog {...v} />}

      {deleteManyConfirm && selectedFiles.size > 0 && (
        <Modal title={t('vault.delete.title')} onClose={() => setDeleteManyConfirm(false)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setDeleteManyConfirm(false)}>{t('common.cancel')}</button>
              <button className="btn btn-danger btn-sm" onClick={handleDeleteSelected}>{tp('vault.delete.goMany', { count: selectedFiles.size })}</button>
            </>
          }
        >
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
            <Mascot src={MASCOT_FRUSTRATED} className="error-mascot" wrapClass="error-mascot" style={{ width: 80 }} />
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', textAlign: 'center' }}>
              {tp('vault.delete.ask', { name: <span key="name" style={{ color: 'var(--danger)' }}>{tp('vault.delete.files', { count: selectedFiles.size, s: selectedFiles.size === 1 ? '' : 's' })}</span> })}<br />
              <span style={{ color: 'var(--t4)', fontSize: 10.5 }}>{t('vault.delete.undone')}</span>
            </div>
          </div>
        </Modal>
      )}

      {dropModal && (
        <Modal title={t('vault.drop.title')} onClose={() => setDropModal(null)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setDropModal(null)}>{t('common.cancel')}</button>
              <button className="btn btn-secondary btn-sm" onClick={() => { setDropModal(null); handleOpenFolder(selectedFolder); }}>{t('vault.drop.openFolder')}</button>
            </>
          }
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', textAlign: 'center', lineHeight: 2 }}>
            {t('vault.drop.dropped')}<span style={{ color: 'var(--accent)' }}>{dropModal.name}</span><br />
            <span style={{ color: 'var(--t4)', fontSize: 10.5 }}>{t('vault.drop.manage')}</span>
          </div>
        </Modal>
      )}

      {previewFile && <MediaPreviewModal file={previewFile} onClose={() => setPreviewFile(null)} onOpenFile={handleOpenFile} />}

      {/* Opened by SYNC OPTIONS; it was only mounted in the grid view, so the
          button in this view did nothing */}
      {syncModal && <SyncPlaylistModal folder={syncModal} onClose={() => setSyncModal(null)} showNotif={showNotif} onRefreshVault={onRefreshVault} isDownloading={isDownloading} onSyncStart={onSyncStart} />}
      <MoveDialog {...v} />
    </>
  );
}

function MoveDialog({ moveModal, setMoveModal, handleMove }) {
  return moveModal && (
    <Modal title={t('vault.move.title')} onClose={() => !moveModal.moving && setMoveModal(null)}
      footer={<>
        <button className="btn btn-secondary btn-sm" disabled={moveModal.moving} onClick={() => setMoveModal(null)}>{t('common.cancel')}</button>
        <button className="btn btn-primary btn-sm" data-tour="vault-move-go" disabled={moveModal.moving} onClick={handleMove}>
          {moveModal.moving ? t('vault.move.moving') : t('vault.move.go')}
        </button>
      </>}>
      <div className="move-folder-body">
        <div><span className="move-folder-label">{t('vault.move.folder')}</span>{moveModal.folder.path}</div>
        <div><span className="move-folder-label">{t('vault.move.into')}</span>{moveModal.into}</div>
        <p>{t('vault.move.body')}</p>
        <p className="move-folder-note">{t('vault.move.note')}</p>
      </div>
    </Modal>
  );
}
