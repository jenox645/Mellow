// Theme Archive's Feed: RECRUIT 募集 (gui/themes/archive/DIRECTION.md), in the HUD language the owner chose
// (small Japanese sci-fi instruments). At the top a console: the halo (the download's gauge) with readouts on
// callout lines around it: the library's totals while idle, live telemetry while downloading. Under it, one
// column of HUD frames: the link, the target (the analyzed video) or a standby reticle, the loadout, save-to and
// the roster. The logic is useFeedPage (pages/feed-logic.js); this view only draws it and calls its handlers.
'use strict';

import { fmtBytes, fmtCount, fmtDuration, fmtEta, fmtSpeed, isLinkLike, timeAgo } from '../../lib/util.js';
import { FileActions, FolderInput, FormatToggles, Pipeline, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { VaultLinkPromptModal } from '../../components/vault-modals.jsx';
import { AUDIO_FORMATS, AUDIO_QUALITIES, CONTAINERS, LOSSLESS_AUDIO, QUALITIES } from '../../lib/constants.js';
import { Callout, Chevrons, Halo, Hatch, HudFrame, Marker, Reticle, Ruler, Slant, TickStrip } from './ornaments.jsx';

export function ArchiveFeedView({
  url, setUrl, handleUrlKeyDown, handleAnalyze, analyzing, analyzeSlow, handlePaste, handleImportFile, importedUrls,
  importedFileName, downloadPath, setDownloadPath, browseDownloadPath, config, optsOpen, setOptsOpen, advOpen,
  setAdvOpen, mode, setMode, quality, setQuality, container, setContainer, audioFmt, setAudioFmt, audioQuality,
  setAudioQuality, toggles, setToggle, startTime, setStartTime, endTime, setEndTime, customFmt, setCustomFmt,
  savingPreset, setSavingPreset, presetName, setPresetName, savePreset, cancelPreset, applyPreset, deletePreset,
  currentOpts, videoChapters, chaptersOpen, setChaptersOpen, chapterSel, chosenChapters, toggleChapter,
  chooseAllChapters, chooseNoChapters, info, fetchingItems, fileName, setFileName, fileExt, estimatedBytes, wontFit,
  diskFree, playlistTotalSecs, itemCount, openPreviousDownload, showPreviousDownload, analyzeWholeList, refreshPlaylistItems,
  handleDownload, submitting, isDownloading, scheduleLater, setScheduleLater, scheduleStart, handleCancel,
  pipelineStage, searchResults, pickSearchResult, pickMany, clearSearch, feedQTab, setFeedQTab, vaultLinkPrompt,
  closeVaultLinkPrompt, promptJustDownload, promptLinkAndDownload, dlState, stats, switchPage, showNotif,
  playlistItems, setPlaylistItems, completedItems, playlistTotalCount, playlistCompletedCount, isPaused, syncJobLabel,
  syncPlan, playlistJobId, onPause, onResume, onClearCompleted,
}) {
  // The loadout sheet opens below the fold: bring it into view when it opens
  const sheet = React.useRef(null);
  React.useEffect(() => {
    if (optsOpen && sheet.current) sheet.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [optsOpen]);

  const live = !!(isDownloading && dlState);
  const linkLike = isLinkLike(url) || !url.trim();
  const pct = dlState && dlState.pct != null ? Number(dlState.pct) || 0 : 0;
  const pending = playlistItems ? playlistItems.length : 0;
  const done = completedItems ? completedItems.length : 0;
  const extras = Object.keys(toggles || {}).filter(k => toggles[k]).length;
  const bitrate = LOSSLESS_AUDIO.includes(audioFmt) ? 'LOSSLESS' : (AUDIO_QUALITIES.find(q => q[0] === audioQuality) || ['', 'BEST'])[1];
  const enter = !url.trim() ? 'PASTE' : !info && !analyzing ? (isLinkLike(url) ? 'ANALYZE' : 'SEARCH') : 'DOWNLOAD';

  let halo;
  if (live) halo = { value: pct / 100, main: isPaused ? 'PAUSE' : Math.round(pct) + '%', sub: isPaused ? 'ON HOLD' : 'RECEIVING', spin: !isPaused };
  else if (analyzing) halo = { value: null, main: 'SCAN', sub: linkLike ? 'ANALYZING' : 'SEARCHING', spin: true };
  else if (info) halo = { value: null, main: 'READY', sub: 'TARGET LOCKED' };
  else halo = { value: null, main: 'IDLE', sub: 'AWAITING LINK' };
  const stateJp = live ? '取得中' : analyzing ? '解析中' : '待機中';

  return (
    <div className="content active ar-page ar-feed">
      <div className="ar-feed-col">
        {/* THE CONSOLE: the halo and its readouts */}
        <section className={'ar-console' + (live ? ' live' : '')} aria-label="Status">
          <div className="ar-console-side">
            {live ? (<>
              <Callout toward="right" live label="SPEED" value={fmtSpeed(dlState.speed)} />
              <Callout toward="right" live label="ETA" value={fmtEta(dlState.eta)} />
            </>) : (<>
              <Callout toward="right" label="RECORDS" value={(stats.total_downloads || 0).toLocaleString()} />
              <Callout toward="right" label="STORAGE" value={fmtBytes(stats.total_size_bytes || 0)} />
            </>)}
          </div>
          <div className="ar-console-core">
            <Halo className="ar-console-halo" size={208} {...halo} />
            <Marker kind="diamond" tone={live ? 'accent' : 'quiet'} className={live || analyzing ? 'live' : ''}>
              {live ? (isPaused ? 'paused' : 'downloading') : analyzing ? 'reading the link' : info ? 'ready to download' : 'standing by'}
              <span lang="ja" className="ar-jp">{stateJp}</span>
            </Marker>
          </div>
          <div className="ar-console-side">
            {live ? (<>
              <Callout toward="left" live label="ITEMS" value={playlistTotalCount > 1 ? (playlistCompletedCount + 1) + ' / ' + playlistTotalCount : '1 / 1'} />
              <Callout toward="left" live label="RECEIVED" value={fmtBytes(dlState.downloaded)} unit={dlState.total ? 'OF ' + fmtBytes(dlState.total) : null} />
            </>) : (<>
              <Callout toward="left" label="SOURCES" value={(stats.by_platform || []).length} />
              <Callout toward="left" label="LIBRARY" value={stats.library_playlists || 0} unit="PLAYLISTS" />
            </>)}
          </div>
        </section>

        {/* LINK */}
        <HudFrame tag="LINK" jp="入力" code={'ENTER · ' + enter} className="ar-link-sec">
          <div className="ar-link" data-tour="feed-url">
            <div className="ar-link-plate">
              <span className="ar-link-mark" aria-hidden="true">›</span>
              <input className="ar-link-input url-input" type="text" value={url} spellCheck={false}
                onChange={e => setUrl(e.target.value)} onKeyDown={handleUrlKeyDown} aria-label="Link or search words"
                placeholder="Paste a link (YouTube or any supported site) — or type words to search YouTube" />
            </div>
            {!info && (
              <button type="button" className="ar-key ink" onClick={handleAnalyze} disabled={analyzing}>
                <span className="ar-key-in">{linkLike ? (analyzing ? 'ANALYZING' : 'ANALYZE') : (analyzing ? 'SEARCHING' : 'SEARCH')}<Chevrons running={analyzing} /></span>
              </button>
            )}
          </div>
          <div className="ar-link-keys">
            <Slant as="button" type="button" data-tour="feed-paste" onClick={handlePaste}>PASTE</Slant>
            <Slant as="button" type="button" data-tour="feed-import" onClick={handleImportFile} title="Import URLs from a .txt file">IMPORT FILE</Slant>
            {importedFileName && <Marker kind="tri" tone="accent">{importedFileName} · {importedUrls ? importedUrls.length : 0} URLS</Marker>}
          </div>
          {analyzeSlow && (
            <div className="ar-alert"><Hatch width={36} tone="ink" />
              STILL ANALYZING — big playlists take a while. If it never finishes, try Config → Network → Force IPv4.
            </div>
          )}
        </HudFrame>

        {live && (
          <ActiveBlock dlState={dlState} info={info} mode={mode} audioFmt={audioFmt} container={container}
            quality={quality} toggles={toggles} isPaused={isPaused} onPause={onPause} onResume={onResume}
            handleCancel={handleCancel} pipelineStage={pipelineStage} pct={pct}
            playlistTotalCount={playlistTotalCount} playlistCompletedCount={playlistCompletedCount} />
        )}
        {live && dlState.library_id && info && (
          <div className="ar-alert"><Hatch width={36} />A SYNC IS RUNNING — your analysis below waits its turn.</div>
        )}

        {searchResults && (
          <SearchRoster results={searchResults} info={info} onClear={clearSearch} onPick={pickSearchResult} onPickMany={pickMany} />
        )}

        {/* TARGET (the analyzed video) or STANDBY */}
        {info ? (
          <HudFrame tag="TARGET" jp="対象" code={[info.platform, info.is_playlist ? 'PLAYLIST' : 'VIDEO'].filter(Boolean).join(' · ').toUpperCase()}
            className="ar-target" data-tour="feed-info">
            <div className="ar-target-grid">
              <div className="ar-target-pic">
                {info.thumbnail ? <img src={info.thumbnail} alt="" /> : <span className="ar-thumb-ph" aria-hidden="true">▶</span>}
                <span className="ar-target-reticle" aria-hidden="true"><i /><i /><i /><i /></span>
                {info.duration ? <span className="ar-thumb-dur">{fmtDuration(info.duration)}</span> : null}
              </div>
              <div className="ar-target-body">
                {!info.is_playlist && info.file_name ? (
                  <div className="ar-ticket-title info-title-edit" data-tour="feed-file-name"
                    title={'Click to rename the file before DOWNLOAD (video: ' + (info.title || '') + ')'}>
                    <span className="info-title-field" data-value={(fileName ?? info.file_name) || info.file_name}>
                      <input className="info-title-input" aria-label="File name" spellCheck={false} size={1}
                        value={fileName ?? info.file_name} placeholder={info.file_name}
                        onChange={e => setFileName(e.target.value)}
                        onKeyDown={e => {
                          if (e.key === 'Enter') e.currentTarget.blur();
                          if (e.key === 'Escape') { setFileName(null); e.currentTarget.blur(); }
                        }} />
                    </span>
                    <span className="ar-ticket-ext">{chosenChapters.length ? ' - 01 …' : ''}.{fileExt}</span>
                    {fileName !== null && fileName !== info.file_name ? (
                      <button type="button" className="ar-ticket-reset" title="Back to the name Config's file name template gives"
                        onClick={() => setFileName(null)}>↺</button>
                    ) : <span className="ar-ticket-pen" aria-hidden="true">✎</span>}
                  </div>
                ) : <div className="ar-ticket-title">{info.title || 'Unknown Title'}</div>}
                <div className="ar-micro">{[info.uploader, info.platform, info.is_playlist ? (info.playlist_count + ' ITEMS') : null].filter(Boolean).join(' · ')}</div>
                {info.previous_download && (
                  <div className="ar-ticket-note" title={info.previous_download.file_path || ''}>
                    <Marker kind="dot" tone="accent">already downloaded {timeAgo(info.previous_download.timestamp)}</Marker>
                    {info.previous_download.exists ? (<>
                      <button type="button" className="ar-link-btn" onClick={openPreviousDownload}>OPEN</button>
                      <button type="button" className="ar-link-btn" onClick={showPreviousDownload}>SHOW IN FOLDER</button>
                    </>) : <span className="ar-micro">file moved or deleted since</span>}
                  </div>
                )}
                {info.from_list && (
                  <div className="ar-ticket-note" data-tour="feed-from-list" title={info.from_list.url}>
                    <Marker kind="tri" tone="ink">{info.from_list.mix ? 'from a youtube mix' : 'from a playlist'}</Marker>
                    <span className="ar-micro">just this video</span>
                    <button type="button" className="ar-link-btn" onClick={analyzeWholeList}>{info.from_list.mix ? 'THE WHOLE MIX' : 'THE WHOLE PLAYLIST'}</button>
                  </div>
                )}
                <div className="ar-target-reads">
                  <div><span className="ar-micro">FORMAT</span><b>{mode === 'video' ? container.toUpperCase() + ' · ' + quality.toUpperCase() : audioFmt.toUpperCase() + ' · ' + bitrate}</b></div>
                  {info.is_playlist && (
                    <div title="Items left to download, and their total length (where the site says)">
                      <span className="ar-micro">ITEMS</span><b>{itemCount || info.playlist_count}{playlistTotalSecs > 0 ? ' · ' + fmtDuration(playlistTotalSecs) : ''}</b>
                    </div>
                  )}
                  {estimatedBytes ? (
                    <div className={wontFit ? 'warn' : ''} title={wontFit ? 'Only ' + fmtBytes(diskFree) + ' free on the download drive' : 'Estimated from the formats the site offers'}>
                      <span className="ar-micro">FILE ≈</span><b>{fmtBytes(estimatedBytes)}{wontFit ? ' · WON\'T FIT' : ''}</b>
                    </div>
                  ) : null}
                  {diskFree ? (
                    <div className="ar-target-disk">
                      <span className="ar-micro">DISK · {fmtBytes(diskFree)} FREE</span>
                      <Ruler value={estimatedBytes ? estimatedBytes / diskFree : 0} width={170} warn={wontFit} />
                    </div>
                  ) : null}
                </div>
              </div>
              <div className="ar-target-act">
                <button type="button" className="ar-key accent big" onClick={handleDownload} disabled={(isDownloading && !scheduleLater) || submitting}>
                  <span className="ar-key-in">{submitting ? 'STARTING…' : scheduleLater ? '⏾ AT ' + scheduleStart : isDownloading ? 'ACTIVE…' : 'DOWNLOAD'}<Chevrons running={submitting} /></span>
                </button>
                <Slant as="button" type="button" on={scheduleLater} onClick={() => setScheduleLater(v => !v)}
                  title={'Queue it to start at ' + scheduleStart + ' (Config → Behavior)'}>⏾ LATER · {scheduleStart}</Slant>
                <Slant as="button" type="button" onClick={handleAnalyze} disabled={analyzing || isDownloading} title="Re-analyze URL">↺ RESCAN</Slant>
              </div>
            </div>
          </HudFrame>
        ) : !searchResults && (
          <HudFrame tag="STANDBY" jp="待機" code="NO TARGET" className="ar-standby" data-tour="feed-info">
            <Reticle size={112} scanning={analyzing} />
            <div className="ar-standby-text">
              <div className="ar-standby-title">{analyzing ? 'ACQUIRING…' : 'NO TARGET'}</div>
              <p>Paste a link, or type words to search YouTube. The video is shown here before anything downloads.</p>
              <TickStrip count={28} lit={analyzing ? 14 : 0} />
            </div>
          </HudFrame>
        )}

        {/* LOADOUT: the options, read at a glance, edited in the sheet */}
        <HudFrame tag="LOADOUT" jp="装備" code={extras + ' EXTRAS' + (chosenChapters.length ? ' · ' + chosenChapters.length + ' CHAPTERS' : '')} className="ar-loadout-sec">
          <div className="ar-loadout-bar">
            <div className="ar-loadout-reads">
              <div><span className="ar-micro">MODE</span><b>{mode === 'video' ? 'VIDEO' : 'AUDIO'}</b></div>
              <div><span className="ar-micro">{mode === 'video' ? 'QUALITY' : 'FORMAT'}</span><b>{mode === 'video' ? quality.toUpperCase() : audioFmt.toUpperCase()}</b></div>
              <div><span className="ar-micro">{mode === 'video' ? 'CONTAINER' : 'BITRATE'}</span><b>{mode === 'video' ? container.toUpperCase() : bitrate}</b></div>
              <div><span className="ar-micro">EXTRAS</span><b>{extras}</b></div>
            </div>
            <button type="button" className={'ar-key line' + (optsOpen ? ' on' : '')} data-tour="feed-options-btn" aria-expanded={optsOpen} onClick={() => setOptsOpen(o => !o)}>
              <span className="ar-key-in">{optsOpen ? 'CLOSE ▴' : 'EDIT ▾'}</span>
            </button>
          </div>
          <div ref={sheet} className={'ar-loadout' + (optsOpen ? ' open' : '')} data-tour="feed-options">
            {optsOpen && (
              <>
                <div className="ar-row" data-tour="feed-presets">
                  <span className="ar-row-label">PRESETS</span>
                  <div className="ar-row-items">
                    {(config.download_presets || []).map(p => (
                      <span key={p.name} className="ar-preset">
                        <button type="button" className="ar-preset-name" title={'Apply "' + p.name + '"'} onClick={() => applyPreset(p)}>{p.name.toUpperCase()}</button>
                        <button type="button" className="ar-preset-x" title="Delete preset" onClick={() => deletePreset(p.name)}>✕</button>
                      </span>
                    ))}
                    {savingPreset ? (
                      <input className="ar-field-input" style={{ width: 150 }} autoFocus placeholder="Preset name…"
                        value={presetName} onChange={e => setPresetName(e.target.value)} onBlur={cancelPreset}
                        onKeyDown={e => { if (e.key === 'Enter') savePreset(); if (e.key === 'Escape') cancelPreset(); }} />
                    ) : <Slant as="button" type="button" title="Save current options as a preset" onClick={() => setSavingPreset(true)}>+ SAVE CURRENT</Slant>}
                  </div>
                </div>
                <div className="ar-modes" role="radiogroup" aria-label="Video or audio">
                  <button type="button" role="radio" aria-checked={mode === 'video'} className={'ar-mode' + (mode === 'video' ? ' on' : '')} onClick={() => setMode('video')}>
                    <span className="ar-key-in"><b>VIDEO</b><i lang="ja">動画</i></span>
                  </button>
                  <button type="button" role="radio" aria-checked={mode === 'audio'} className={'ar-mode' + (mode === 'audio' ? ' on' : '')} onClick={() => setMode('audio')}>
                    <span className="ar-key-in"><b>AUDIO ONLY</b><i lang="ja">音声</i></span>
                  </button>
                </div>
                {mode === 'video' ? (<>
                  <Choice label="QUALITY" items={QUALITIES.map(q => [q, q.toUpperCase()])} value={quality} onChange={setQuality} />
                  <Choice label="CONTAINER" items={CONTAINERS.map(c => [c, c.toUpperCase()])} value={container} onChange={setContainer} />
                </>) : (<>
                  <Choice label="FORMAT" items={AUDIO_FORMATS.map(f => [f, f.toUpperCase()])} value={audioFmt} onChange={setAudioFmt} />
                  <Choice label="BITRATE" items={AUDIO_QUALITIES} value={audioQuality} onChange={setAudioQuality} off={LOSSLESS_AUDIO.includes(audioFmt)}
                    title={LOSSLESS_AUDIO.includes(audioFmt) ? audioFmt.toUpperCase() + ' is lossless: bitrate does not apply' : 'Target bitrate of the converted file'} />
                </>)}
                <div className="ar-toggles" data-tour="feed-toggles">
                  <FormatToggles values={toggles} onChange={setToggle} media={mode} hints={{
                    embed_subs: 'Embedded in the video — languages: ' + (config.sub_langs || 'en')
                      + (config.keep_sub_files ? ', also kept as .srt files' : '') + ' (Config → Download Defaults)',
                  }} />
                </div>
                {videoChapters.length > 0 && (
                  <div className="ar-fold">
                    <button type="button" className="ar-fold-head" aria-expanded={chaptersOpen} onClick={() => setChaptersOpen(o => !o)}>
                      {chaptersOpen ? '▾' : '▸'} CHAPTERS · {videoChapters.length}
                      {chosenChapters.length > 0 && <span className="ar-accent"> · {chosenChapters.length} CHOSEN</span>}
                    </button>
                    {chaptersOpen && (
                      <div className="ar-fold-body">
                        <div className="ar-micro ar-fold-note">
                          <span>EACH CHOSEN CHAPTER IS SAVED AS ITS OWN FILE (CLIP START/END IS IGNORED).</span>
                          <button type="button" className="ar-link-btn" onClick={chooseAllChapters}>ALL</button>
                          <button type="button" className="ar-link-btn" onClick={chooseNoChapters}>NONE</button>
                        </div>
                        <div className="ar-chapters">
                          {videoChapters.map(c => (
                            <label key={c.index} className="ar-chapter">
                              <input type="checkbox" checked={chapterSel.has(c.index)} onChange={() => toggleChapter(c.index)} />
                              <span className="ar-chapter-no">{String(c.index).padStart(2, '0')}</span>
                              <span className="ar-chapter-time">{fmtDuration(c.start)} – {fmtDuration(c.end)}</span>
                              <span className="ar-chapter-title">{c.title}</span>
                            </label>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
                <div className="ar-fold" data-tour="feed-advanced">
                  <button type="button" className="ar-fold-head" data-tour="feed-advanced-toggle" aria-expanded={advOpen} onClick={() => setAdvOpen(o => !o)}>
                    {advOpen ? '▾' : '▸'} ADVANCED · CLIP · CUSTOM FORMAT
                  </button>
                  <div className={'ar-fold-body ar-adv' + (advOpen ? ' open' : '')} data-tour="feed-advanced-body">
                    <label><span className="ar-micro">CLIP START (HH:MM:SS)</span>
                      <input className="ar-field-input" value={startTime} onChange={e => setStartTime(e.target.value)} placeholder="00:01:30" /></label>
                    <label><span className="ar-micro">CLIP END (HH:MM:SS)</span>
                      <input className="ar-field-input" value={endTime} onChange={e => setEndTime(e.target.value)} placeholder="00:03:00" /></label>
                    <label className="wide"><span className="ar-micro">CUSTOM FORMAT STRING</span>
                      <input className="ar-field-input" value={customFmt} onChange={e => setCustomFmt(e.target.value)} placeholder="bv[height<=1080]+ba/best" /></label>
                  </div>
                </div>
              </>
            )}
          </div>
        </HudFrame>

        <HudFrame tag="SAVE TO" jp="保存先" className="ar-saveto" data-tour="feed-save-to">
          <FolderInput value={downloadPath} onChange={setDownloadPath} recent={config.recent_output_dirs}
            placeholder={'Default — ' + (config.output_dir || 'set in Config') + ((config.recent_output_dirs || []).length ? '   (↑ recent folders)' : '')}
            onBrowse={browseDownloadPath} />
        </HudFrame>

        <HudFrame tag="ROSTER" jp="待機" code={pending + ' WAITING · ' + done + ' DONE'} className="ar-roster">
          <div className="ar-roster-head">
            <div className="ar-roster-tabs" role="tablist">
              <button type="button" role="tab" aria-selected={feedQTab === 'pending'} className={'ar-rtab' + (feedQTab === 'pending' ? ' on' : '')} onClick={() => setFeedQTab('pending')}>
                <span className="ar-key-in">PENDING <b>{pending}</b></span>
              </button>
              <button type="button" role="tab" aria-selected={feedQTab === 'completed'} className={'ar-rtab' + (feedQTab === 'completed' ? ' on' : '')} onClick={() => setFeedQTab('completed')}>
                <span className="ar-key-in">COMPLETED <b>{done}</b></span>
              </button>
            </div>
            {feedQTab === 'completed' && done > 0 && onClearCompleted && <button type="button" className="ar-link-btn danger" onClick={onClearCompleted}>CLEAR ✕</button>}
            {url && <button type="button" className="ar-link-btn" title="Refresh the list" onClick={refreshPlaylistItems}>↻ REFRESH</button>}
          </div>
          {feedQTab === 'pending' ? (
            pending > 0 ? (
              <div className="ar-roster-body">
                <SyncBanner plan={syncPlan} label={syncJobLabel} />
                <PendingList items={playlistItems} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif} maxHeight={320}
                  skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} />
              </div>
            ) : (syncPlan || syncJobLabel) ? <SyncBanner plan={syncPlan} label={syncJobLabel} />
              : fetchingItems ? <div className="ar-empty-line"><Chevrons running /> FETCHING PLAYLIST ITEMS…</div>
              : <div className="ar-empty-line"><Marker kind="dot" tone="quiet">nothing waiting</Marker>
                <button type="button" className="ar-link-btn" onClick={() => switchPage('queue')}>VIEW QUEUE →</button></div>
          ) : (
            <ol className="ar-done-list">
              {(completedItems || []).slice(0, 12).map((item, i) => (
                <li key={i} className="ar-done">
                  <span className="ar-done-no">{String(i + 1).padStart(2, '0')}</span>
                  {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />
                    : <span className="ar-thumb-ph small" aria-hidden="true">✓</span>}
                  <div className="ar-done-text">
                    <div className="ar-done-title">{item.title || 'Unknown'}</div>
                    <div className="ar-micro">DONE · {item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}</div>
                  </div>
                  <FileActions path={item.file_path} />
                </li>
              ))}
              {done === 0 && <li className="ar-empty-line">NO COMPLETED ITEMS YET</li>}
            </ol>
          )}
        </HudFrame>
      </div>

      {vaultLinkPrompt && (
        <VaultLinkPromptModal info={info} url={url} config={config} opts={currentOpts()}
          onClose={closeVaultLinkPrompt} onJustDownload={promptJustDownload}
          onLinkAndDownload={promptLinkAndDownload} showNotif={showNotif} />
      )}
    </div>
  );
}

// A row of choices (quality, container, format, bitrate)
function Choice({ label, items, value, onChange, off = false, title }) {
  return (
    <div className="ar-row" title={title}>
      <span className="ar-row-label">{label}</span>
      <div className={'ar-row-items' + (off ? ' off' : '')} role="radiogroup" aria-label={label}>
        {items.map(([v, text]) => (
          <button key={v} type="button" role="radio" aria-checked={value === v} className={'ar-choice' + (value === v ? ' on' : '')} onClick={() => onChange(v)}>
            <span className="ar-key-in">{text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

// The download in progress: what, how far; pause / cancel; the pipeline stages
function ActiveBlock({ dlState, info, mode, audioFmt, container, quality, toggles, isPaused, onPause, onResume,
  handleCancel, pipelineStage, pct, playlistTotalCount, playlistCompletedCount }) {
  const thumb = dlState.current_item_thumb || (info && info.thumbnail);
  return (
    <HudFrame tag={isPaused ? 'ON HOLD' : 'NOW DOWNLOADING'} jp="取得中"
      code={playlistTotalCount > 1 ? (playlistCompletedCount + 1) + ' / ' + playlistTotalCount : (isPaused ? 'PAUSED' : 'LIVE')}
      className={'ar-active' + (isPaused ? ' paused' : '')} data-tour="feed-progress">
      <div className="ar-active-row">
        {thumb ? <img className="ar-active-thumb" src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} />
          : <span className="ar-thumb-ph ar-active-thumb" aria-hidden="true">▶</span>}
        <div className="ar-active-text">
          {info && info.is_playlist && dlState.current_item_title && <div className="ar-micro">FROM · {(info.title || '').toUpperCase().slice(0, 40)}</div>}
          <div className="ar-active-title">{dlState.current_item_title || (info && info.title) || dlState.filename || 'Downloading…'}</div>
          <div className="ar-micro">
            {[mode === 'audio' ? audioFmt.toUpperCase() : container.toUpperCase(), mode !== 'audio' ? quality.toUpperCase() : null,
              toggles.sponsorblock ? 'SPONSORBLOCK' : null, info && info.platform].filter(Boolean).join(' · ')}
          </div>
        </div>
        <span className="ar-active-keys">
          {isPaused ? <Slant as="button" type="button" on onClick={onResume}>▶ RESUME</Slant>
            : <Slant as="button" type="button" onClick={onPause}>⏸ PAUSE</Slant>}
          <Slant as="button" type="button" className="danger" onClick={handleCancel}>CANCEL</Slant>
        </span>
      </div>
      <div className="ar-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
        <span className="ar-bar-fill" style={{ transform: `scaleX(${Math.max(0, Math.min(1, pct / 100))})` }} />
        <span className="ar-bar-ticks" aria-hidden="true" />
      </div>
      <Pipeline stage={pipelineStage} />
    </HudFrame>
  );
}

// YouTube search results as a numbered roster: click one to analyze it, tick several to list them
function SearchRoster({ results, info, onPick, onPickMany, onClear }) {
  const [ticked, setTicked] = React.useState(() => new Set());
  React.useEffect(() => { setTicked(new Set()); }, [results]);
  const tick = (e, key) => {
    e.stopPropagation();
    setTicked(prev => { const next = new Set(prev); if (next.has(key)) next.delete(key); else next.add(key); return next; });
  };
  const chosen = results.items.filter(i => ticked.has(i.url));
  return (
    <HudFrame tag="SEARCH" code={chosen.length ? chosen.length + ' TICKED' : results.items.length + ' RESULTS'} className="ar-search">
      <div className="ar-roster-head">
        <span className="ar-search-q">“{results.query}”</span>
        {chosen.length > 0 && (
          <button type="button" className="ar-key accent small" data-tour="search-pick-many"
            title="Put the ticked videos in one list, then DOWNLOAD them with the options below"
            onClick={() => onPickMany(chosen)}><span className="ar-key-in">LIST {chosen.length} ›</span></button>
        )}
        <button type="button" className="ar-link-btn" title="Close the results" onClick={onClear}>CLEAR ✕</button>
      </div>
      <ol className="ar-results">
        {results.items.map((item, i) => {
          const picked = info && (info.webpage_url === item.url || info.id === item.id);
          return (
            <li key={item.url || item.idx} className={'ar-result' + (picked ? ' picked' : '')} title="Analyze this one" onClick={() => onPick(item)}>
              <span className={'ar-check' + (ticked.has(item.url) ? ' on' : '')} role="checkbox" aria-checked={ticked.has(item.url)}
                title="Tick to download several" onClick={e => tick(e, item.url)} />
              <span className="ar-result-no">{String(i + 1).padStart(2, '0')}</span>
              {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />
                : <span className="ar-thumb-ph small" aria-hidden="true">▶</span>}
              <div className="ar-result-text">
                <div className="ar-result-title">{item.title || item.url}</div>
                <div className="ar-micro">{[item.uploader, item.view_count != null ? fmtCount(item.view_count) + ' VIEWS' : null].filter(Boolean).join(' · ')}</div>
              </div>
              <span className="ar-result-dur">{item.duration ? fmtDuration(item.duration) : '—'}</span>
              <span className={'ar-result-st' + (picked ? ' on' : '')}>{picked ? 'PICKED' : 'ANALYZE'}</span>
            </li>
          );
        })}
      </ol>
    </HudFrame>
  );
}
