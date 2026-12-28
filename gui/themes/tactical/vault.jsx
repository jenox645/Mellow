// Tactical's Vault: the STORAGE INDEX. The folders are numbered bays in an index that stays on the left
// (each with its share of the vault as a segment bar and a sync lamp); the right side is the vault's
// allocation until a bay is opened, then that bay's record: big name, readouts, its actions as a word
// menu, the sync report, and its files as a ruled table (☰ LIST) or framed covers (SM / MD / LG).
// It draws what useVaultPage returns (gui/pages/vault-logic.js); the dialogs are Classic's own
// (VaultRootDialogs / VaultFolderDialogs), so every action works the same.
'use strict';

import { fmtBytes, fmtDate, fmtPct, fmtWait, timeAgo } from '../../lib/util.js';
import { dateLocale, language, t } from '../../lib/i18n.js';
import { ListBlock } from '../../components/common.jsx';
import { LyricsMark, SubfolderMark } from '../../components/media-mark.jsx';
import { MISSING_HINT, isVideoExt } from '../../pages/vault-logic.js';
import { SyncReport, VaultFolderDialogs, VaultRootDialogs } from '../../pages/vault.jsx';
import { Ico } from '../../components/icons.jsx';
import { ThumbImg } from '../../components/thumb-img.jsx';
import { Brackets, Caption, Hatch, LabelBlock, Node, Reg, SegBar } from './ornaments.jsx';
import { PageHead } from './feed.jsx';

const CARD_MIN = { sm: '130px', md: '175px', lg: '240px' };
const pad2 = n => String(n).padStart(2, '0');

// How long ago, as the lamps and readouts write it: "3H", without its "ago"
const ago = when => timeAgo(when).replace(/ ago$|^il y a /i, '').toUpperCase();

function lampOf(folder) {
  if (folder.missing) return ['err', t('tactical.vault.lampMissing')];
  if (folder.sync_failures > 0) return ['err', folder.sync_failures > 1 ? t('tactical.vault.lampFailures', { count: folder.sync_failures }) : t('tactical.vault.lampFailed')];
  if (folder.last_synced) return ['ok', t('tactical.vault.lampSynced', { when: ago(folder.last_synced) })];
  if (folder.playlist_count > 0 || folder.library_id) return ['link', t('tactical.vault.lampLinked')];
  if (folder.watched) return ['', t('tactical.vault.lampWatched')];
  return ['', t('tactical.vault.lampLocal')];
}

export function TacticalVaultView(v) {
  const {
    vaultFolders, selectedFolder, setSelectedFolder, onAddVault, budgets, refreshAll, syncAll, cardMenuData,
    setCardMenuData, handleWatchFolder, dragOver, handleDragOver, handleDragLeave, handleDrop, setSyncModal,
    setDupModal, isDownloading,
  } = v;
  const total = vaultFolders.reduce((s, f) => s + (f.size_bytes || 0), 0);
  const files = vaultFolders.reduce((s, f) => s + (f.item_count || 0), 0);
  const largest = Math.max(1, ...vaultFolders.map(f => f.size_bytes || 0));
  const [totNum, totUnit] = fmtBytes(total).split(' ');
  const open = !!selectedFolder;

  return (
    <div className={'content active' + (dragOver ? ' drag-over' : '')}
      onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
      <div className="tx-page">
        <PageHead num="03" kicker={t('tactical.vault.kicker')} title={t('tactical.vault.title')} jp="保管庫">
          <button type="button" className="tx-btn go" data-tour="vault-add" onClick={onAddVault}>{t('tactical.vault.addPlaylist')}</button>
        </PageHead>

        <div className={'tv' + (dragOver ? ' drag-over' : '')}>
          {/* A — the index of bays */}
          <div className="tx-block tv-index">
            <div className="tv-index-head">
              <Caption num="A" title={t('tactical.vault.index')} jp="索引"><span className="tx-micro">{t('tactical.vault.bays', { count: pad2(vaultFolders.length) })}</span></Caption>
              <div className="tv-total">
                <span className="tv-total-num">{totNum}<small>{totUnit}</small></span>
                <span className="tx-micro">{t('tactical.vault.across', { count: files.toLocaleString(dateLocale()) })}</span>
              </div>
              <div className="tv-share" aria-hidden="true">
                {vaultFolders.map((f, i) => (
                  <i key={f.path} className={f.path === selectedFolder ? 'on' : ''}
                    style={{ flex: Math.max((f.size_bytes || 0) / Math.max(total, 1), 0.012), '--i': i }} />
                ))}
              </div>
              <div className="tx-menu">
                <button type="button" onClick={refreshAll} title={t('tactical.vault.refreshHint')}>{t('tactical.vault.refresh')}</button>
                <button type="button" data-tour="vault-sync-all" onClick={syncAll} disabled={isDownloading}
                  title={t('tactical.vault.syncAllHint')}>{t('tactical.vault.syncAll')}</button>
                <button type="button" data-tour="vault-dupes" onClick={() => setDupModal(true)} title={t('tactical.vault.dupesHint')}>{t('tactical.vault.dupes')}</button>
                <button type="button" data-tour="vault-watch" onClick={handleWatchFolder} title={t('tactical.vault.watchHint')}>{t('tactical.vault.watch')}</button>
              </div>
            </div>

            {vaultFolders.length === 0 ? (
              <div className="tv-empty" data-tour="vault-folders">
                <div className="tf-sleep" role="img" aria-label={t('tactical.vault.asleepEmpty')} />
                <span>{t('tactical.vault.empty')}</span>
                <button type="button" className="tx-btn" onClick={onAddVault}>{t('tactical.vault.emptyAdd')}</button>
              </div>
            ) : (
              <div className="tv-bays" data-tour="vault-folders" role="list">
                {vaultFolders.map((folder, i) => {
                  const [lamp, lampText] = lampOf(folder);
                  const over = budgets[folder.path] && folder.size_bytes > budgets[folder.path];
                  const on = folder.path === selectedFolder;
                  return (
                    <div key={folder.path} role="listitem" className={'tv-bay' + (on ? ' on' : '')} style={{ '--i': i }}
                      data-folder-name={folder.name} title={folder.path}
                      onClick={() => setSelectedFolder(folder.path)}>
                      <LabelBlock value={pad2(i + 1)} />
                      <div className="tv-bay-name">{folder.name}</div>
                      <div className="tv-bay-meta">
                        <span>{t('tactical.vault.media', { count: folder.item_count || 0, size: fmtBytes(folder.size_bytes) })}{budgets[folder.path] ? ' / ' + fmtBytes(budgets[folder.path]) : ''}</span>
                        <SegBar value={(folder.size_bytes || 0) / largest} segments={12} className={on ? 'hot' : over ? 'err' : ''} />
                      </div>
                      <div className="tv-bay-side">
                        <span className={'tv-lamp ' + lamp}
                          title={folder.missing ? MISSING_HINT
                            : folder.sync_failures > 0 && folder.sync_retry_in > 0 ? t('tactical.vault.retryIn', { wait: fmtWait(folder.sync_retry_in) }) : undefined}>
                          <i aria-hidden="true" />{over ? t('tactical.vault.overBudget') : lampText}
                        </span>
                        <span className="tv-bay-tools">
                          {(folder.playlist_count > 0 || folder.library_id) && (
                            <button type="button" title={t('tactical.vault.sync')} aria-label={t('tactical.vault.syncOf', { name: folder.name })}
                              onClick={e => { e.stopPropagation(); setSyncModal(folder); }}>↻</button>
                          )}
                          {!open && (
                            <button type="button" data-tour={i === 0 ? 'vault-card-menu' : undefined} title={t('tactical.vault.menu')}
                              aria-label={t('tactical.vault.menuOf', { name: folder.name })}
                              onClick={e => {
                                e.stopPropagation();
                                if (cardMenuData && cardMenuData.folder.path === folder.path) { setCardMenuData(null); return; }
                                const rect = e.currentTarget.getBoundingClientRect();
                                setCardMenuData({ folder, top: rect.bottom + 4, right: window.innerWidth - rect.right });
                              }}>⋮</button>
                          )}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="tv-detail">
            {open ? <FolderRecord v={v} /> : (
              <Allocation folders={vaultFolders} total={total} onOpen={setSelectedFolder} />
            )}
          </div>
        </div>
      </div>

      {open ? (
        <>
          <VaultFolderDialogs {...v} />
          {/* The index stays beside an open bay, so its dialogs (Dupes, + Watch's archive prompt, a bay's
              stats/rename/link) must stay mounted too; the ones both sets draw (sync, move, drop) and the
              ⋮ menu (hidden while a bay is open) come from the folder's set, so they never show twice */}
          <VaultRootDialogs {...v} syncModal={null} moveModal={null} dropModal={null} cardMenuData={null} />
        </>
      ) : <VaultRootDialogs {...v} />}
    </div>
  );
}

// The vault before a bay is opened: where the space goes, biggest first
function Allocation({ folders, total, onOpen }) {
  const rows = folders.map((f, i) => ({ f, n: i + 1 })).sort((a, b) => (b.f.size_bytes || 0) - (a.f.size_bytes || 0));
  return (
    <div className="tx-block tv-overview tx-bracketed">
      <Brackets />
      <div style={{ gridColumn: '1 / -1' }}><Caption num="B" title={t('tactical.vault.allocation')} jp="配分" /></div>
      <div className="tv-legend" style={{ gridColumn: '1 / -1' }}>
        {rows.length === 0 && <div className="tv-hint"><Reg />{t('tactical.vault.nothingStored')}</div>}
        {rows.map(({ f, n }) => {
          const share = (f.size_bytes || 0) / Math.max(total, 1);
          return (
            <div key={f.path} className="tv-legend-row" onClick={() => onOpen(f.path)} title={t('tactical.vault.openFolder', { name: f.name })}>
              <span>{pad2(n)}</span>
              <span className="nm">{f.name}</span>
              <span className="r">{fmtBytes(f.size_bytes)}</span>
              <span className="r">{fmtPct(share * 100, share < 0.1 ? 1 : 0)}</span>
              <span style={{ gridColumn: '2 / -1' }}><SegBar value={share} segments={60} /></span>
            </div>
          );
        })}
      </div>
      <div className="tv-hint" style={{ gridColumn: '1 / -1' }}><Node kind="triangle" />{t('tactical.vault.selectBay')}</div>
    </div>
  );
}

// One bay opened: its record and its files
function FolderRecord({ v }) {
  const {
    vaultFolders, selectedFolder, setSelectedFolder, folderName, selectedFolderMeta, libEntry, lastSynced, canSync,
    syncingId, handleSync, syncReport, retrySyncItem, taggableCount, setRetagOpen, loadFolder, handleOpenFolder,
    pickMoveTarget, setSyncModal, vaultScale, setScale, files, shownFiles, fileBlocks, loading, fileThumbs, fileThumbUrl,
    vaultSearch, setVaultSearch, vaultSort, setVaultSort, randomizerCount, setRandomizerCount, randomizedFiles,
    setRandomizedFiles, handleRandomize, handlePlayAll, handlePlayRandom, filesBoxRef, marquee, onFileClick,
    selectedFiles, setSelectedFiles, selectionMode, setSelectionMode, showChecks, handlePlaySelected,
    setDeleteManyConfirm, setCtxMenu,
    songsWithoutLyrics, lyricsRun, handleLyrics, handleSavePlaylist, lengthsRun, handleLengths,
  } = v;
  const bay = Math.max(0, vaultFolders.findIndex(f => f.path === selectedFolder)) + 1;
  const size = selectedFolderMeta ? fmtBytes(selectedFolderMeta.size_bytes).split(' ') : ['—', ''];
  const picks = randomizedFiles ? new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size : 0;
  const report = syncReport;
  const failed = report && report.failed ? (Array.isArray(report.failed) ? report.failed.length : report.failed) : 0;

  const marks = (file) => {
    const picked = selectedFiles.has(file.path);
    const rand = randomizedFiles && randomizedFiles.some(f => f.path === file.path);
    return (rand && !picked ? ' rand-selected' : '') + (picked ? ' file-selected' : '');
  };
  // Everything a file reads: a block is drawn again only when one changes (common.ListBlock)
  const fileDeps = [selectedFiles, randomizedFiles, fileThumbs, showChecks, selectionMode, shownFiles, vaultScale, language()];
  // Where each block starts in the list, for the files' numbers
  const starts = fileBlocks.reduce((at, block) => [...at, at[at.length - 1] + block.length], [0]);
  const menu = (file) => (
    <div className="lib-menu" title={t('tactical.vault.fileMenu')} onClick={(e) => {
      e.stopPropagation();
      const rect = e.currentTarget.getBoundingClientRect();
      setCtxMenu({ file, x: rect.right, y: rect.bottom });
    }}><Ico name="dots" /></div>
  );
  const thumb = (file, framed) => (
    <span className="tv-thumb">
      {isVideoExt(file.ext) ? '▶' : '♫'}
      {/* asks again while the server is still making the picture (a 1-pixel placeholder first, #126) */}
      {fileThumbs && <ThumbImg src={fileThumbUrl(file)} />}
      {framed && <Brackets size={7} inset={3} />}
      {showChecks && <span className={'tv-check' + (selectedFiles.has(file.path) ? ' on' : '')}>{selectedFiles.has(file.path) && '✓'}</span>}
    </span>
  );

  return (
    <>
      <div className="tx-block tv-folder-head tx-bracketed">
        <Brackets />
        <div className="tv-crumb" data-tour="vault-back">
          <button type="button" onClick={() => setSelectedFolder(null)}>{t('tactical.vault.back')}</button>
          <span title={selectedFolder}>{selectedFolder}</span>
          {libEntry && <span className="tx-micro" style={{ marginLeft: 'auto', flexShrink: 0 }}>{t('tactical.vault.playlist', { name: libEntry.name })}</span>}
        </div>
        <div className="tv-fname">
          <LabelBlock value={pad2(bay)} caption={t('tactical.vault.bay')} />
          <h2 title={folderName}>{folderName}</h2>
        </div>
        <div className="tv-readouts">
          <LabelBlock className="dark" value={files.length} caption={t('tactical.vault.mediaCaption')} />
          <LabelBlock className="dark" value={size[0]} caption={size[1] || t('tactical.vault.size')} />
          <LabelBlock className="dark" value={lastSynced ? ago(lastSynced) : '—'}
            caption={lastSynced ? t('tactical.vault.lastSync') : (libEntry || canSync) ? t('tactical.vault.neverSynced') : t('tactical.vault.notLinked')} />
          {failed > 0 && <Hatch>{t('tactical.vault.failedLast', { count: failed })}</Hatch>}
        </div>
        {report && <div className="tv-report" data-tour="vault-report"><SyncReport report={report} onRetry={retrySyncItem} /></div>}
        <div className="tv-actions">
          {canSync && (
            <button type="button" className="tx-btn amber" data-tour="vault-sync" onClick={handleSync} disabled={!!syncingId}>
              {syncingId ? t('tactical.vault.syncing') : t('tactical.vault.syncNow')}
            </button>
          )}
          <div className="tx-menu">
            {canSync && selectedFolderMeta && (
              <button type="button" data-tour="vault-sync-options" title={t('vault.folder.syncOptionsHint')}
                onClick={() => setSyncModal(selectedFolderMeta)}>{t('tactical.vault.syncOptions')}</button>
            )}
            {taggableCount > 0 && (
              <button type="button" data-tour="vault-retag" onClick={() => setRetagOpen(true)}
                title={t('vault.folder.retagHint')}>{t('tactical.vault.retag')}</button>
            )}
            {canSync && (
              <button type="button" data-tour="vault-lengths" onClick={handleLengths}
                title={t(lengthsRun ? 'vault.folder.lengthsStopHint' : 'vault.folder.lengthsHint')}>
                {lengthsRun ? t('vault.folder.lengthsRunning', { done: lengthsRun.done, total: lengthsRun.total || '…' }) : t('vault.folder.lengths')}
              </button>
            )}
            {(songsWithoutLyrics > 0 || lyricsRun) && (
              <button type="button" data-tour="vault-lyrics" onClick={handleLyrics}
                title={lyricsRun ? t('vault.folder.lyricsStopHint') : t('vault.folder.lyricsHint', { count: songsWithoutLyrics })}>
                {lyricsRun ? t('vault.folder.lyricsRunning', { done: lyricsRun.done, total: lyricsRun.total || '…' }) : t('vault.folder.lyrics')}
              </button>
            )}
            <button type="button" onClick={() => loadFolder(selectedFolder)}>{t('tactical.vault.refresh')}</button>
            <button type="button" data-tour="vault-open" onClick={() => handleOpenFolder(selectedFolder)}>{t('tactical.vault.openExplorer')}</button>
            <button type="button" data-tour="vault-move" title={t('vault.folder.moveHint')}
              onClick={() => pickMoveTarget(selectedFolderMeta || { path: selectedFolder, name: folderName })}>{t('tactical.vault.move')}</button>
          </div>
          <div className="tx-segsel" data-tour="vault-view" role="radiogroup" aria-label={t('tactical.vault.shownAs')}>
            {['list', 'sm', 'md', 'lg'].map(s => (
              <button key={s} type="button" role="radio" aria-checked={vaultScale === s} className={vaultScale === s ? 'on' : ''}
                title={s === 'list' ? t('tactical.vault.listHint') : t('tactical.vault.covers', { size: t('vault.scale.' + { sm: 'small', md: 'medium', lg: 'large' }[s]) })}
                onClick={() => setScale(s)}>{s === 'list' ? t('vault.scale.list') : s.toUpperCase()}</button>
            ))}
          </div>
        </div>
      </div>

      <div className="tx-block">
        <div ref={filesBoxRef} className="vault-files-area" onMouseDown={marquee.onMouseDown}>
          {!loading && files.length > 0 && (
            <>
              <div className="tv-tools" data-tour="vault-tools">
                <label className="tv-search">
                  <span className="tx-micro">{t('tactical.vault.find')}</span>
                  <input placeholder={t('tactical.vault.findHint')} value={vaultSearch} onChange={e => setVaultSearch(e.target.value)} />
                </label>
                <select className="tv-sort" value={vaultSort} onChange={e => setVaultSort(e.target.value)} aria-label={t('tactical.vault.sortBy')}>
                  <option value="name">{t('tactical.vault.sortName')}</option>
                  <option value="size">{t('tactical.vault.sortSize')}</option>
                  <option value="date">{t('tactical.vault.sortDate')}</option>
                </select>
                <span className="tv-randgrp" data-tour="vault-random">
                  <span className="tx-micro">{t('tactical.vault.random')}</span>
                  <span className="tv-rand">
                    <button type="button" aria-label={t('tactical.vault.fewer')} onClick={() => setRandomizerCount(c => Math.max(1, (Number(c) || 1) - 1))}>−</button>
                    <input type="number" inputMode="numeric" min={1} max={Math.max(1, files.length)} aria-label={t('tactical.vault.howMany')}
                      value={randomizerCount} onFocus={e => e.target.select()}
                      onChange={e => setRandomizerCount(e.target.value === '' ? ''
                        : Math.max(1, Math.min(Math.max(1, files.length), parseInt(e.target.value, 10) || 1)))}
                      onBlur={() => setRandomizerCount(c => Number(c) || 1)}
                      onKeyDown={e => { if (e.key === 'Enter') handleRandomize(); }} />
                    <button type="button" aria-label={t('tactical.vault.oneMore')} onClick={() => setRandomizerCount(c => Math.min(files.length || 99, (Number(c) || 0) + 1))}>+</button>
                  </span>
                  <button type="button" className="tx-btn" onClick={handleRandomize}>{t('tactical.vault.pick')}</button>
                </span>
                <button type="button" className="tx-btn go" data-tour="vault-play-all" onClick={handlePlayAll}
                  disabled={!shownFiles.length} title={t('vault.folder.playAllHint')}>{t('tactical.vault.playAll', { count: shownFiles.length })}</button>
                <button type="button" className="tx-btn" data-tour="vault-playlist" onClick={handleSavePlaylist}
                  title={t('vault.folder.savePlaylistHint')}>{t('vault.folder.savePlaylist')}</button>
                <button type="button" className={'tx-btn' + (selectionMode ? ' on' : '')} data-tour="vault-select"
                  onClick={() => { setSelectionMode(s => !s); setSelectedFiles(new Set()); }}>
                  {selectionMode ? t('tactical.vault.exitSelect') : t('tactical.vault.select')}
                </button>
              </div>
              <div className="tv-sel">
                {randomizedFiles ? (
                  <>
                    <b>{t('tactical.vault.picked', { count: picks })}</b>
                    <button type="button" className="tx-btn go" onClick={handlePlayRandom}>{t('tactical.vault.play', { count: picks })}</button>
                    <button type="button" className="tx-btn" onClick={() => { setRandomizedFiles(null); setSelectedFiles(new Set()); setSelectionMode(false); }}>{t('tactical.vault.clear')}</button>
                  </>
                ) : selectedFiles.size > 0 ? (
                  <>
                    <b>{t('tactical.vault.selected', { count: selectedFiles.size })}</b>
                    <div className="tx-menu">
                      <button type="button" onClick={() => setSelectedFiles(new Set(shownFiles.map(f => f.path)))}>{t('tactical.vault.all')}</button>
                      <button type="button" onClick={() => setSelectedFiles(new Set())}>{t('tactical.vault.none')}</button>
                    </div>
                    <button type="button" className="tx-btn go" onClick={handlePlaySelected}>{t('tactical.vault.play', { count: selectedFiles.size })}</button>
                    <button type="button" className="tx-btn danger" onClick={() => setDeleteManyConfirm(true)}>{t('tactical.vault.delete', { count: selectedFiles.size })}</button>
                  </>
                ) : (
                  <span>{t('tactical.vault.shown', { shown: shownFiles.length, count: files.length })}</span>
                )}
              </div>
            </>
          )}

          {loading ? (
            <div className="tv-empty"><Reg size={13} />{t('tactical.vault.reading')}</div>
          ) : files.length === 0 ? (
            <div className="tv-empty">
              <div className="tf-sleep" role="img" aria-label={t('tactical.vault.asleepFolder')} />
              <span>{t('tactical.vault.noMedia')}</span>
              <span style={{ color: 'var(--t4)' }}>{t('tactical.vault.noMediaSub')}</span>
            </div>
          ) : (
            <div className="tv-files vault-files" data-tour="vault-files">
              {vaultScale === 'list' ? (
                <div className="tv-table" role="list">
                  {fileBlocks.map((block, b) => <ListBlock key={b} items={block} deps={fileDeps} render={(file, i) => (
                    <div key={file.path} role="listitem" data-select-key={file.path} style={{ '--i': starts[b] + i }}
                      className={'tv-row' + marks(file)} onClick={e => onFileClick(e, file)}>
                      <span className="n">{pad2(starts[b] + i + 1)}</span>
                      {thumb(file, false)}
                      <span className="nm" title={file.name}><span>{file.name.replace(/\.[^.]+$/, '')}</span><SubfolderMark file={file} /></span>
                      <span className={'x ' + (isVideoExt(file.ext) ? 'v' : 'a')}>{file.ext.toUpperCase()}<LyricsMark file={file} /></span>
                      <span className="sz">{fmtBytes(file.size_bytes)}</span>
                      <span className="dt">{file.created ? fmtDate(file.created * 1000) : ''}</span>
                      {menu(file)}
                    </div>
                  )} />)}
                </div>
              ) : (
                <div className="tv-grid" style={{ '--tv-card-min': CARD_MIN[vaultScale] || CARD_MIN.md }}>
                  {fileBlocks.map((block, b) => <ListBlock key={b} items={block} deps={fileDeps} render={(file, i) => (
                    <div key={file.path} data-select-key={file.path} style={{ '--i': starts[b] + i }}
                      className={'tv-card tx-bracketed' + marks(file)} onClick={e => onFileClick(e, file)}>
                      {thumb(file, true)}
                      <span className="tv-fmt">{file.ext.toUpperCase()}</span>
                      <div className="tv-card-body">
                        <span className="nm" title={file.name}>{file.name.replace(/\.[^.]+$/, '')}</span>
                        <SubfolderMark file={file} />
                        <span className="m">{fmtBytes(file.size_bytes)}<LyricsMark file={file} /></span>
                        <span className="m">{file.created ? fmtDate(file.created * 1000) : ''}</span>
                      </div>
                      {menu(file)}
                    </div>
                  )} />)}
                </div>
              )}
            </div>
          )}
          {marquee.overlay}
        </div>
      </div>
    </>
  );
}
