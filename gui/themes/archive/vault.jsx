// Theme Archive's Vault: the ARCHIVE CABINET 保管庫 (gui/themes/archive/DIRECTION.md). The folders are
// numbered drawers on the left, always in reach; the right shows the cabinet's index (a drawn chart of what
// each drawer holds) or the open drawer: its files on a contact sheet or a numbered list. The logic is
// useVaultPage (pages/vault-logic.js); the dialogs are the Vault's shared ones (VaultDialogs).
'use strict';

import { fmtBytes, fmtDate, fmtWait, timeAgo } from '../../lib/util.js';
import { MediaMark } from '../../components/media-mark.jsx';
import { isVideoExt } from '../../pages/vault-logic.js';
import { SyncReport, VaultDialogs } from '../../pages/vault.jsx';
import { Crops, DrawerPull, Hatch, LabelBlock, LineArt, Slant } from './ornaments.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');
const stem = name => name.replace(/\.[^.]+$/, '');

export function ArchiveVaultView(props) {
  const {
    vaultFolders, selectedFolder, setSelectedFolder, onAddVault, budgets, folderMosaics, gridScale, vaultScale,
    setScale, refreshAll, syncAll, cardMenuData, setCardMenuData, cardMenuRef, openFolderStats, generateArchive,
    handleVaultRemove, pickMoveTarget, handleWatchFolder, dragOver, handleDragOver, handleDragLeave, handleDrop,
    setLinkPlModal, setSyncModal, setRenameModal, setDupModal, folderName, selectedFolderMeta, libEntry, lastSynced,
    canSync, syncingId, handleSync, syncReport, retrySyncItem, taggableCount, setRetagOpen, files, shownFiles,
    loading, loadFolder, fileThumbs, fileThumbUrl, vaultSearch, setVaultSearch, vaultSort, setVaultSort,
    handleOpenFile, handleOpenFolder, handleDeleteFile, ctxMenu, setCtxMenu, ctxMenuRef, setPreviewFile,
    randomizerCount, setRandomizerCount, randomizedFiles, setRandomizedFiles, handleRandomize, handlePlayAll,
    handlePlayRandom, filesBoxRef, marquee, onFileClick, selectedFiles, setSelectedFiles, selectionMode,
    setSelectionMode, showChecks, handlePlaySelected, setDeleteManyConfirm,
  } = props;

  // In the folders view the SM/MD/LG choice is the drawers' size; in a folder, the files' (☰ = the list)
  const drawerScale = selectedFolder ? 'sm' : gridScale;
  const openIndex = vaultFolders.findIndex(f => f.path === selectedFolder);
  const totalFiles = vaultFolders.reduce((n, f) => n + (f.item_count || 0), 0);
  const totalBytes = vaultFolders.reduce((n, f) => n + (f.size_bytes || 0), 0);

  const toggleMenu = (e, folder) => {
    e.stopPropagation();
    if (cardMenuData && cardMenuData.folder.path === folder.path) { setCardMenuData(null); return; }
    const rect = e.currentTarget.getBoundingClientRect();
    setCardMenuData({ folder, top: rect.bottom + 4, right: window.innerWidth - rect.right });
  };

  return (
    <div className={'content active ar-page ar-vault' + (dragOver ? ' drag-over' : '') + (selectedFolder ? ' open' : ' ' + gridScale)}
      onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>

      {/* A: THE CABINET */}
      <aside className="ar-cabinet">
        <div className="ar-sec-head">
          <LabelBlock n="A" label="CABINET" jp="保管庫" />
          <span className="ar-micro">{vaultFolders.length} DRAWERS · {totalFiles.toLocaleString()} FILES · {fmtBytes(totalBytes)}</span>
        </div>
        <div className="ar-cabinet-keys">
          <Slant as="button" type="button" className="key-accent" data-tour="vault-add" onClick={onAddVault}>+ ADD PLAYLIST</Slant>
          <Slant as="button" type="button" data-tour="vault-watch" onClick={handleWatchFolder}>WATCH FOLDER</Slant>
          {vaultFolders.some(f => f.playlist_count > 0) && (
            <Slant as="button" type="button" data-tour="vault-sync-all" title="Sync all folders with linked playlists" onClick={syncAll}>↻ SYNC ALL</Slant>
          )}
          <Slant as="button" type="button" data-tour="vault-dupes" title="Find duplicate files across folders" onClick={() => setDupModal(true)}>⧉ DUPES</Slant>
          <Slant as="button" type="button" title="Refresh vault" onClick={refreshAll}>↻</Slant>
          {!selectedFolder && (
            <span className="ar-size-keys" title="Drawer size">
              {['sm', 'md', 'lg'].map(s => (
                <button key={s} type="button" className={'ar-choice' + (gridScale === s ? ' on' : '')} onClick={() => setScale(s)}>
                  <span className="ar-key-in">{s.toUpperCase()}</span>
                </button>
              ))}
            </span>
          )}
        </div>

        {vaultFolders.length === 0 ? (
          <div className="ar-cabinet-empty" data-tour="vault-folders">
            <LineArt name="sleeping" width={170} />
            <div>
              <div className="ar-slot-title">THE CABINET IS EMPTY</div>
              <p className="ar-micro">ADD A PLAYLIST TO KEEP IN SYNC, OR WATCH A FOLDER YOU ALREADY HAVE.</p>
              <button type="button" className="ar-link-btn" onClick={onAddVault}>+ ADD PLAYLIST</button>
            </div>
          </div>
        ) : (
          <ol className={'ar-drawers ' + drawerScale} data-tour="vault-folders">
            {vaultFolders.map((folder, i) => {
              const open = folder.path === selectedFolder;
              const over = budgets[folder.path] && folder.size_bytes > budgets[folder.path];
              const thumbs = (folderMosaics[folder.path] || []).slice(0, drawerScale === 'lg' ? 4 : 3);
              const linked = folder.playlist_count > 0 || folder.library_id;
              return (
                <li key={folder.path} className={'ar-drawer' + (open ? ' open' : '')} style={{ animationDelay: Math.min(i, 12) * 30 + 'ms' }}>
                  <button type="button" className="ar-drawer-face" aria-current={open ? 'true' : undefined}
                    onClick={() => setSelectedFolder(open ? null : folder.path)} title={folder.path}>
                    <span className="ar-drawer-no">{pad(i + 1)}</span>
                    <span className="ar-drawer-text">
                      <span className="ar-drawer-name">{folder.name}</span>
                      <span className="ar-drawer-path">{folder.path}</span>
                      <span className="ar-drawer-state">
                        {folder.sync_failures > 0 ? (
                          <span className="bad" title="Open the folder to see the last sync's report">
                            <i className="ar-tri" aria-hidden="true" />
                            {folder.sync_failures > 1 ? 'LAST ' + folder.sync_failures + ' SYNCS FAILED' : 'LAST SYNC FAILED'}
                            {folder.sync_retry_in > 0 ? ' · RETRY IN ' + fmtWait(folder.sync_retry_in) : ''}
                          </span>
                        ) : folder.last_synced ? (
                          <span>SYNCED {timeAgo(folder.last_synced).toUpperCase()}</span>
                        ) : folder.watched ? <span>WATCHED FOLDER</span> : linked ? <span>NEVER SYNCED</span> : <span>NO PLAYLIST</span>}
                        {folder.library_name && <span className="lib">↻ {folder.library_name}</span>}
                        {over && <span className="bad" title={'Over the ' + fmtBytes(budgets[folder.path]) + ' budget'}>OVER BUDGET</span>}
                      </span>
                    </span>
                    {drawerScale !== 'sm' && thumbs.length > 0 && (
                      <span className="ar-drawer-thumbs" aria-hidden="true">
                        {thumbs.map((t, k) => <img key={k} src={t} alt="" onError={e => { e.target.style.visibility = 'hidden'; }} />)}
                      </span>
                    )}
                    <span className="ar-drawer-count">
                      <b>{(folder.item_count || 0).toLocaleString()}</b>
                      <span className="ar-micro">{fmtBytes(folder.size_bytes)}{budgets[folder.path] ? ' / ' + fmtBytes(budgets[folder.path]) : ''}</span>
                    </span>
                    <DrawerPull className="ar-drawer-pull" />
                  </button>
                  <span className="ar-drawer-side">
                    {linked && (
                      <button type="button" className="ar-drawer-btn" title="Sync" onClick={e => { e.stopPropagation(); setSyncModal(folder); }}>↻</button>
                    )}
                    <button type="button" className="ar-drawer-btn" title="More" aria-haspopup="menu"
                      data-tour={i === 0 ? 'vault-card-menu' : undefined} onClick={e => toggleMenu(e, folder)}>⋮</button>
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </aside>

      {/* B: THE INDEX, or THE OPEN DRAWER */}
      <div className="ar-vault-main">
        {!selectedFolder ? (
          <CabinetIndex folders={vaultFolders} budgets={budgets} totalBytes={totalBytes} totalFiles={totalFiles}
            onOpen={setSelectedFolder} />
        ) : (
          <>
            <div className="ar-drawer-head">
              <span className="ar-drawer-big">{openIndex >= 0 ? pad(openIndex + 1) : '—'}</span>
              <div className="ar-drawer-title">
                <div className="ar-micro" data-tour="vault-back">
                  <button type="button" className="ar-link-btn" onClick={() => setSelectedFolder(null)}>‹ CABINET</button>
                  {'  '}· OPEN DRAWER · {canSync ? 'PLAYLIST LINKED' : 'NO PLAYLIST'}
                </div>
                <h2>{folderName}</h2>
                <div className="ar-micro ar-drawer-where" title={selectedFolder}>{selectedFolder}</div>
              </div>
              {canSync && (
                <button type="button" className="ar-key accent" data-tour="vault-sync" onClick={handleSync} disabled={!!syncingId}>
                  <span className="ar-key-in">{syncingId ? 'SYNCING…' : '↻ SYNC NOW'}</span>
                </button>
              )}
            </div>

            <div className="ar-drawer-figures">
              <div><span className="ar-micro">FILES</span><b>{files.length.toLocaleString()}</b></div>
              <div><span className="ar-micro">SIZE</span><b>{fmtBytes(files.reduce((n, f) => n + (f.size_bytes || 0), 0))}</b></div>
              <div><span className="ar-micro">LAST SYNC</span><b>{lastSynced ? timeAgo(lastSynced).toUpperCase() : '—'}</b></div>
              <div><span className="ar-micro">PLAYLIST</span><b className="small">{libEntry ? libEntry.name : canSync ? 'LINKED' : '—'}</b></div>
              <div className="ar-drawer-view" data-tour="vault-view" role="radiogroup" aria-label="How files are shown">
                {['list', 'sm', 'md', 'lg'].map(s => (
                  <button key={s} type="button" role="radio" aria-checked={vaultScale === s} className={'ar-choice' + (vaultScale === s ? ' on' : '')}
                    title={s === 'list' ? 'One line per file: name, type, size, date' : 'Cards, ' + { sm: 'small', md: 'medium', lg: 'large' }[s]}
                    onClick={() => setScale(s)}><span className="ar-key-in">{s === 'list' ? '☰' : s.toUpperCase()}</span></button>
                ))}
              </div>
            </div>

            <div className="ar-drawer-tools">
              {canSync && selectedFolderMeta && (
                <Slant as="button" type="button" data-tour="vault-sync-options" title="Sync options / selective playlist sync"
                  onClick={() => setSyncModal(selectedFolderMeta)}>SYNC OPTIONS</Slant>
              )}
              {taggableCount > 0 && (
                <Slant as="button" type="button" data-tour="vault-retag" title="Album, track numbers and artists for the songs in this folder"
                  onClick={() => setRetagOpen(true)}>♪ RE-TAG</Slant>
              )}
              <Slant as="button" type="button" data-tour="vault-open" onClick={() => handleOpenFolder(selectedFolder)}>OPEN IN EXPLORER</Slant>
              <Slant as="button" type="button" data-tour="vault-move" title="Move this folder somewhere else; its playlists, sync settings and history follow"
                onClick={() => pickMoveTarget(selectedFolderMeta || { path: selectedFolder, name: folderName })}>⇄ MOVE</Slant>
              <Slant as="button" type="button" title="Read the folder again" onClick={() => loadFolder(selectedFolder)}>↻ REFRESH</Slant>
            </div>

            {(libEntry || canSync || syncReport) && (
              <div className="ar-report" data-tour="vault-report">
                <span className="ar-report-tag">LAST SYNC</span>
                <span className="ar-micro">{lastSynced ? 'SYNCED ' + timeAgo(lastSynced).toUpperCase() : 'NEVER SYNCED'}</span>
                {syncReport ? <SyncReport report={syncReport} onRetry={retrySyncItem} /> : null}
              </div>
            )}

            <div ref={filesBoxRef} className="vault-files-area ar-files-area" onMouseDown={marquee.onMouseDown}>
              {!loading && files.length > 0 && (
                <>
                  <div className="ar-files-bar" data-tour="vault-tools">
                    <label className="ar-search">
                      <span className="ar-micro">FIND</span>
                      <input className="ar-field-input" placeholder="Search in this drawer" value={vaultSearch}
                        onChange={e => setVaultSearch(e.target.value)} />
                    </label>
                    <span className="ar-row-items" role="radiogroup" aria-label="Sort">
                      <span className="ar-micro">SORT</span>
                      {[['name', 'NAME'], ['size', 'SIZE'], ['date', 'DATE']].map(([v, t]) => (
                        <button key={v} type="button" role="radio" aria-checked={vaultSort === v}
                          className={'ar-choice' + (vaultSort === v ? ' on' : '')} onClick={() => setVaultSort(v)}>
                          <span className="ar-key-in">{t}</span>
                        </button>
                      ))}
                    </span>
                    <span className="ar-micro ar-files-count">{shownFiles.length} OF {files.length}</span>
                  </div>
                  <div className="ar-files-bar" data-tour="vault-random">
                    <button type="button" className="ar-key accent small" data-tour="vault-play-all" onClick={handlePlayAll}
                      disabled={!shownFiles.length} title="Play every file shown here, in this order">
                      <span className="ar-key-in">▶ PLAY ALL ({shownFiles.length})</span>
                    </button>
                    <span className="ar-stepper" title="How many files to pick at random">
                      <button type="button" onClick={() => setRandomizerCount(c => Math.max(1, (Number(c) || 1) - 1))} aria-label="One fewer">−</button>
                      <input type="number" inputMode="numeric" min={1} max={Math.max(1, files.length)}
                        aria-label="How many files to pick" value={randomizerCount}
                        onFocus={e => e.target.select()}
                        onChange={e => setRandomizerCount(e.target.value === '' ? ''
                          : Math.max(1, Math.min(Math.max(1, files.length), parseInt(e.target.value, 10) || 1)))}
                        onBlur={() => setRandomizerCount(c => Number(c) || 1)}
                        onKeyDown={e => { if (e.key === 'Enter') handleRandomize(); }} />
                      <button type="button" onClick={() => setRandomizerCount(c => Math.min(files.length || 99, (Number(c) || 0) + 1))} aria-label="One more">+</button>
                    </span>
                    <Slant as="button" type="button" onClick={handleRandomize}>⤨ PICK AT RANDOM</Slant>
                    {randomizedFiles && (
                      <>
                        <span className="ar-micro ar-accent">{new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size} PICKED</span>
                        <Slant as="button" type="button" on onClick={handlePlayRandom}>▶ PLAY ({new Set([...randomizedFiles.map(f => f.path), ...selectedFiles]).size})</Slant>
                        <Slant as="button" type="button" title="Forget the pick" onClick={() => { setRandomizedFiles(null); setSelectedFiles(new Set()); setSelectionMode(false); }}>✕</Slant>
                      </>
                    )}
                    <span className="ar-files-gap" />
                    <Slant as="button" type="button" on={selectionMode} data-tour="vault-select"
                      onClick={() => { setSelectionMode(s => !s); setSelectedFiles(new Set()); }}>
                      {selectionMode ? 'EXIT SELECT' : '☐ SELECT'}
                    </Slant>
                  </div>
                  {selectedFiles.size > 0 ? (
                    <div className="ar-files-bar ar-selection">
                      <b>{selectedFiles.size} SELECTED</b>
                      <button type="button" className="ar-link-btn" onClick={() => setSelectedFiles(new Set(shownFiles.map(f => f.path)))}>ALL</button>
                      <button type="button" className="ar-link-btn" onClick={() => setSelectedFiles(new Set())}>NONE</button>
                      <Slant as="button" type="button" on onClick={handlePlaySelected}>▶ PLAY ({selectedFiles.size})</Slant>
                      <Slant as="button" type="button" className="danger" onClick={() => setDeleteManyConfirm(true)}>DELETE ({selectedFiles.size})</Slant>
                    </div>
                  ) : (
                    <div className="ar-micro ar-sel-hint">DRAG OVER FILES · CTRL+CLICK · SHIFT+CLICK A RANGE</div>
                  )}
                </>
              )}

              {loading ? (
                <div className="ar-empty-line">OPENING THE DRAWER…</div>
              ) : files.length === 0 ? (
                <div className="ar-drawer-empty">
                  <Hatch width={120} height={12} tone="ink" />
                  <div className="ar-slot-title">NOTHING IN THIS DRAWER</div>
                  <div className="ar-micro">DOWNLOAD SOMETHING TO THIS FOLDER, OR SYNC ITS PLAYLIST.</div>
                </div>
              ) : vaultScale === 'list' ? (
                <ol className="ar-file-list" data-tour="vault-files">
                  {shownFiles.map((file, i) => (
                    <li key={file.path} data-select-key={file.path} className={'ar-file-row' + marks(file, selectedFiles, randomizedFiles)}
                      onClick={e => onFileClick(e, file)}>
                      <span className="ar-file-no">{pad(i + 1, 3)}</span>
                      {thumb(file, true, fileThumbs, fileThumbUrl, showChecks, selectedFiles)}
                      <span className="ar-file-name" title={file.name}>{stem(file.name)}</span>
                      <span className={'ar-file-fmt' + (isVideoExt(file.ext) ? ' video' : '')}>{file.ext.toUpperCase()}</span>
                      <span className="ar-file-size">{fmtBytes(file.size_bytes)}</span>
                      <span className="ar-file-date">{file.created ? fmtDate(file.created * 1000) : ''}</span>
                      {menu(file, setCtxMenu)}
                    </li>
                  ))}
                </ol>
              ) : (
                <div className={'ar-sheet ' + vaultScale} data-tour="vault-files">
                  {shownFiles.map((file, i) => (
                    <div key={file.path} data-select-key={file.path} className={'ar-file' + marks(file, selectedFiles, randomizedFiles)}
                      onClick={e => onFileClick(e, file)}>
                      {thumb(file, false, fileThumbs, fileThumbUrl, showChecks, selectedFiles, i)}
                      <div className="ar-file-title" title={file.name}>{stem(file.name)}</div>
                      <div className="ar-micro">{fmtBytes(file.size_bytes)}{file.created ? ' · ' + fmtDate(file.created * 1000) : ''}</div>
                      {menu(file, setCtxMenu)}
                    </div>
                  ))}
                </div>
              )}
              {marquee.overlay}
            </div>
          </>
        )}
      </div>

      {cardMenuData && (
        <div className="vfc-menu-popup ar-menu" ref={cardMenuRef} role="menu" style={{ top: cardMenuData.top, right: cardMenuData.right }}
          onClick={e => e.stopPropagation()}>
          <div className="vfc-menu-item" onClick={() => openFolderStats(cardMenuData.folder)}>Stats &amp; Budget</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setLinkPlModal(cardMenuData.folder); }}>Link Playlist</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setSyncModal(cardMenuData.folder); }}>Sync</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); handleOpenFolder(cardMenuData.folder.path); }}>Open in Explorer</div>
          <div className="vfc-menu-item" onClick={() => { setCardMenuData(null); setRenameModal({ folder: cardMenuData.folder, name: cardMenuData.folder.name }); }}>Rename</div>
          <div className="vfc-menu-item" onClick={() => pickMoveTarget(cardMenuData.folder)}
            title="Move the folder somewhere else; its playlists, sync settings and history follow">Move to…</div>
          <div className="vfc-menu-item" onClick={() => generateArchive(cardMenuData.folder)}>Generate Archive File</div>
          <div className="vfc-menu-item danger" onClick={() => handleVaultRemove(cardMenuData.folder)}>Remove from Vault</div>
        </div>
      )}

      {ctxMenu && (
        <div className="ctx-menu ar-menu" ref={ctxMenuRef} role="menu" style={{ left: ctxMenu.x, top: ctxMenu.y }} onClick={e => e.stopPropagation()}>
          <div className="ctx-item" onClick={() => { setPreviewFile(ctxMenu.file); setCtxMenu(null); }}>▶ Preview in App</div>
          <div className="ctx-item" onClick={() => { handleOpenFile(ctxMenu.file.path); setCtxMenu(null); }}>↗ Open in Player</div>
          <div className="ctx-item" onClick={() => { handleOpenFolder(ctxMenu.file.path); setCtxMenu(null); }}>▤ Open in Explorer</div>
          <div className="ctx-item danger" onClick={() => handleDeleteFile(ctxMenu.file)}>✕ Delete</div>
        </div>
      )}

      <VaultDialogs where={selectedFolder ? 'all' : 'root'} {...props} />
    </div>
  );
}

// What a file is marked with: picked by the randomizer, selected
function marks(file, selectedFiles, randomizedFiles) {
  const picked = selectedFiles.has(file.path);
  const rand = randomizedFiles && randomizedFiles.some(f => f.path === file.path);
  return (rand && !picked ? ' rand' : '') + (picked ? ' sel' : '');
}

// A file's picture (its cover or frame, else the drawn disc / film mark) with its number plate.
// A plain function, not a component: a component made here would remount every thumbnail on each render
function thumb(file, small, fileThumbs, fileThumbUrl, showChecks, selectedFiles, i) {
  return (
    <span className={'ar-thumb' + (small ? ' small' : '')}>
      <MediaMark video={isVideoExt(file.ext)} small={small} />
      {fileThumbs && (
        <img src={fileThumbUrl(file)} loading="lazy" decoding="async" draggable={false} alt=""
          onError={e => { e.target.style.display = 'none'; }} onLoad={e => { e.target.style.display = ''; }} />
      )}
      {!small && <span className="ar-thumb-no">{pad(i + 1, 3)}</span>}
      {!small && <span className={'ar-thumb-ext' + (isVideoExt(file.ext) ? ' video' : '')}>{file.ext.toUpperCase()}</span>}
      {showChecks && <span className={'ar-thumb-check' + (selectedFiles.has(file.path) ? ' on' : '')} aria-hidden="true" />}
    </span>
  );
}

function menu(file, setCtxMenu) {
  return (
    <button type="button" className="ar-file-menu lib-menu" title="More" aria-haspopup="menu" onClick={e => {
      e.stopPropagation();
      const rect = e.currentTarget.getBoundingClientRect();
      setCtxMenu({ file, x: rect.right, y: rect.bottom });
    }}>⋯</button>
  );
}

// No drawer open: the cabinet's index, each drawer's share of the space as a slanted bar on one scale
function CabinetIndex({ folders, budgets, totalBytes, totalFiles, onOpen }) {
  const max = Math.max(1, ...folders.map(f => Math.max(f.size_bytes || 0, budgets[f.path] || 0)));
  return (
    <section className="ar-index">
      <Crops />
      <div className="ar-sec-head">
        <LabelBlock n="B" label="INDEX" />
        <span className="ar-micro">WHAT EACH DRAWER HOLDS · OPEN ONE ON THE LEFT</span>
      </div>
      <div className="ar-index-totals">
        <div><span className="ar-micro">DRAWERS</span><b>{folders.length}</b></div>
        <div><span className="ar-micro">FILES</span><b>{totalFiles.toLocaleString()}</b></div>
        <div><span className="ar-micro">SPACE</span><b>{fmtBytes(totalBytes)}</b></div>
        <div><span className="ar-micro">LINKED</span><b>{folders.filter(f => f.playlist_count > 0 || f.library_id).length}</b></div>
      </div>
      <ol className="ar-index-rows">
        {folders.map((f, i) => {
          const share = (f.size_bytes || 0) / max;
          const budget = budgets[f.path] ? budgets[f.path] / max : null;
          const over = budgets[f.path] && f.size_bytes > budgets[f.path];
          return (
            <li key={f.path} className="ar-index-row" style={{ animationDelay: Math.min(i, 14) * 30 + 'ms' }}>
              <button type="button" onClick={() => onOpen(f.path)} title={'Open ' + f.name}>
                <span className="ar-index-no">{pad(i + 1)}</span>
                <span className="ar-index-name">{f.name}</span>
                <span className="ar-index-bar" aria-hidden="true">
                  <span className={'fill' + (over ? ' over' : '')} style={{ transform: `scaleX(${share})` }} />
                  {budget != null && <span className="budget" style={{ left: (budget * 100) + '%' }} />}
                </span>
                <span className="ar-index-fig">{fmtBytes(f.size_bytes)}</span>
                <span className="ar-index-fig dim">{(f.item_count || 0).toLocaleString()} FILES</span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className="ar-index-scale ar-micro" aria-hidden="true"><span>0</span><span>{fmtBytes(max / 2)}</span><span>{fmtBytes(max)}</span></div>
    </section>
  );
}
