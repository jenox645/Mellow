// Theme Archive's Feed: RECRUIT 募集 (gui/themes/archive/DIRECTION.md). Mellow stands on the left with her
// halo (the download's gauge) and a ledger of totals; on the right the link goes in, an analyzed video
// becomes a recruit ticket, the loadout sheet holds the options, and the roster lists what waits.
// The logic is useFeedPage (pages/feed-logic.js); this view only draws it and calls its handlers.
'use strict';

import { fmtBytes, fmtCount, fmtDuration, fmtEta, fmtSpeed, isLinkLike, timeAgo } from '../../lib/util.js';
import { FileActions, FolderInput, FormatToggles, Pipeline, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { VaultLinkPromptModal } from '../../components/vault-modals.jsx';
import { AUDIO_FORMATS, AUDIO_QUALITIES, CONTAINERS, LOSSLESS_AUDIO, QUALITIES } from '../../lib/constants.js';
import { Chevrons, Crops, Halo, Hatch, LabelBlock, LineArt, Rarity, Ruler, Slant } from './ornaments.jsx';

// The quality as a rarity tier (★★★ = the best the site has)
const TIER = { best: 3, '4k': 3, '1080p': 2, '720p': 1, '480p': 0, '360p': 0 };

// Mellow draws on the first time each drawing appears in a session, then never again
const drawn = new Set();
function useFirstAppearance(name) {
  return React.useMemo(() => {
    if (drawn.has(name)) return false;
    drawn.add(name);
    return true;
  }, [name]);
}

export function ArchiveFeedView({
  url, setUrl, handleUrlKeyDown, handleAnalyze, analyzing, analyzeSlow, handlePaste, handleImportFile, importedUrls,
  importedFileName, downloadPath, setDownloadPath, browseDownloadPath, config, optsOpen, setOptsOpen, advOpen,
  setAdvOpen, mode, setMode, quality, setQuality, container, setContainer, audioFmt, setAudioFmt, audioQuality,
  setAudioQuality, toggles, setToggle, startTime, setStartTime, endTime, setEndTime, customFmt, setCustomFmt,
  savingPreset, setSavingPreset, presetName, setPresetName, savePreset, cancelPreset, applyPreset, deletePreset,
  currentOpts, videoChapters, chaptersOpen, setChaptersOpen, chapterSel, chosenChapters, toggleChapter,
  chooseAllChapters, chooseNoChapters, info, fetchingItems, fileName, setFileName, fileExt, estimatedBytes, wontFit,
  diskFree, playlistTotalSecs, openPreviousDownload, showPreviousDownload, analyzeWholeList, refreshPlaylistItems,
  handleDownload, submitting, isDownloading, scheduleLater, setScheduleLater, scheduleStart, handleCancel,
  pipelineStage, searchResults, pickSearchResult, pickMany, clearSearch, feedQTab, setFeedQTab, vaultLinkPrompt,
  closeVaultLinkPrompt, promptJustDownload, promptLinkAndDownload, dlState, stats, switchPage, showNotif,
  playlistItems, setPlaylistItems, completedItems, playlistTotalCount, playlistCompletedCount, isPaused, syncJobLabel,
  syncPlan, playlistJobId, onPause, onResume, onClearCompleted,
}) {
  const awake = !!(info || isDownloading);
  // The loadout sheet opens below the fold: bring it into view when it opens
  const sheet = React.useRef(null);
  React.useEffect(() => {
    if (optsOpen && sheet.current) sheet.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [optsOpen]);
  const art = awake ? 'peace' : 'sleeping';
  const drawArt = useFirstAppearance(art);
  const linkLike = isLinkLike(url) || !url.trim();
  const pct = dlState && dlState.pct != null ? Number(dlState.pct) || 0 : 0;
  const pending = playlistItems ? playlistItems.length : 0;
  const done = completedItems ? completedItems.length : 0;
  const extras = Object.keys(toggles || {}).filter(k => toggles[k]).length;
  const bitrate = LOSSLESS_AUDIO.includes(audioFmt) ? 'LOSSLESS'
    : (AUDIO_QUALITIES.find(q => q[0] === audioQuality) || ['', 'BEST'])[1];
  const loadout = mode === 'video'
    ? `VIDEO · ${quality.toUpperCase()} · ${container.toUpperCase()}`
    : `AUDIO · ${audioFmt.toUpperCase()} · ${bitrate}`;

  let halo;
  if (isDownloading && dlState) {
    halo = { value: pct / 100, main: isPaused ? 'PAUSE' : Math.round(pct) + '%', sub: isPaused ? 'ON HOLD' : fmtSpeed(dlState.speed), spin: !isPaused };
  } else if (analyzing) {
    halo = { value: null, main: '· · ·', sub: linkLike ? 'ANALYZING' : 'SEARCHING', spin: true };
  } else if (info) {
    halo = { value: null, main: 'READY', sub: 'TIER ' + (mode === 'video' ? quality.toUpperCase() : audioFmt.toUpperCase()) };
  } else {
    halo = { value: null, main: 'IDLE', sub: 'PASTE A LINK' };
  }
  const stateLine = isDownloading ? (isPaused ? 'PAUSED' : 'DOWNLOADING') : analyzing ? 'READING THE LINK'
    : info ? 'READY TO DOWNLOAD' : 'WAITING FOR A LINK';

  return (
    <div className="content active ar-page ar-feed">
      <aside className="ar-stage">
        <div className="ar-stage-head">
          <LabelBlock n="00" label="MELLOW" jp={isDownloading ? '取得中' : analyzing ? '解析中' : '待機中'} />
          <div className="ar-micro ar-stage-line">{stateLine}</div>
        </div>
        <Halo className="ar-stage-halo" size={176} {...halo} />
        <LineArt key={art} name={art} draw={drawArt} className={'ar-stage-art ' + art} />
        <dl className="ar-ledger">
          <div><dt>RECORDS</dt><dd>{(stats.total_downloads || 0).toLocaleString()}</dd></div>
          <div><dt>STORAGE</dt><dd>{fmtBytes(stats.total_size_bytes || 0)}</dd></div>
          <div><dt>SOURCES</dt><dd>{(stats.by_platform || []).length}</dd></div>
          <div><dt>LIBRARY</dt><dd>{stats.library_playlists || 0}</dd></div>
        </dl>
      </aside>

      <div className="ar-feed-col">
        {/* 01 LINK */}
        <section className="ar-sec">
          <div className="ar-sec-head">
            <LabelBlock n="01" label="LINK" jp="入力" />
            <span className="ar-micro">
              ENTER: {!url.trim() ? 'PASTE' : !info && !analyzing ? (isLinkLike(url) ? 'ANALYZE' : 'SEARCH') : 'DOWNLOAD'}
            </span>
          </div>
          <div className="ar-link" data-tour="feed-url">
            <div className="ar-link-plate">
              <input className="ar-link-input url-input" type="text" value={url} spellCheck={false}
                onChange={e => setUrl(e.target.value)} onKeyDown={handleUrlKeyDown}
                aria-label="Link or search words"
                placeholder="Paste a link (YouTube or any supported site) — or type words to search YouTube" />
            </div>
            {!info && (
              <button type="button" className="ar-key ink" onClick={handleAnalyze} disabled={analyzing}>
                <span className="ar-key-in">
                  {linkLike ? (analyzing ? 'ANALYZING…' : 'ANALYZE') : (analyzing ? 'SEARCHING…' : 'SEARCH')}
                  <Chevrons running={analyzing} />
                </span>
              </button>
            )}
          </div>
          <div className="ar-link-keys">
            <Slant as="button" type="button" data-tour="feed-paste" onClick={handlePaste}>PASTE</Slant>
            <Slant as="button" type="button" data-tour="feed-import" onClick={handleImportFile} title="Import URLs from a .txt file">IMPORT FILE</Slant>
            {importedFileName && (
              <span className="ar-micro ar-accent">↑ {importedFileName} ({importedUrls ? importedUrls.length : 0} URLS)</span>
            )}
          </div>
          {analyzeSlow && (
            <div className="ar-alert"><Hatch width={36} tone="ink" />
              STILL ANALYZING — big playlists take a while. If it never finishes, try Config → Network → Force IPv4.
            </div>
          )}
        </section>

        {/* NOW DOWNLOADING */}
        {isDownloading && dlState && (
          <ActiveBlock dlState={dlState} info={info} mode={mode} audioFmt={audioFmt} container={container}
            quality={quality} toggles={toggles} isPaused={isPaused} onPause={onPause} onResume={onResume}
            handleCancel={handleCancel} pipelineStage={pipelineStage} pct={pct}
            playlistTotalCount={playlistTotalCount} playlistCompletedCount={playlistCompletedCount} />
        )}
        {isDownloading && dlState && dlState.library_id && info && (
          <div className="ar-alert"><Hatch width={36} />A SYNC IS RUNNING — your analysis below waits its turn.</div>
        )}

        {searchResults && (
          <SearchRoster results={searchResults} info={info} onClear={clearSearch} onPick={pickSearchResult} onPickMany={pickMany} />
        )}

        {/* 02 RECRUIT TICKET */}
        {info ? (
          <section className="ar-ticket" data-tour="feed-info">
            <Crops />
            <div className="ar-ticket-thumb">
              {info.thumbnail ? <img src={info.thumbnail} alt="" /> : <span className="ar-thumb-ph" aria-hidden="true">▶</span>}
              {info.duration ? <span className="ar-thumb-dur">{fmtDuration(info.duration)}</span> : null}
              <span className="ar-thumb-fmt">{mode === 'audio' ? audioFmt.toUpperCase() : container.toUpperCase()}</span>
            </div>
            <div className="ar-ticket-body">
              <div className="ar-ticket-tier">
                <Rarity tier={mode === 'video' ? (TIER[quality] ?? 0) : (LOSSLESS_AUDIO.includes(audioFmt) ? 3 : 2)} />
                <span className="ar-micro">TIER · {loadout}</span>
              </div>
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
              ) : (
                <div className="ar-ticket-title">{info.title || 'Unknown Title'}</div>
              )}
              <div className="ar-micro ar-ticket-meta">
                {[info.uploader, info.platform, info.is_playlist ? (info.playlist_count + ' ITEMS') : null].filter(Boolean).join(' · ')}
              </div>
              {info.previous_download && (
                <div className="ar-ticket-note" title={info.previous_download.file_path || ''}>
                  <span className="ar-stamp-tag">✓ ALREADY DOWNLOADED {timeAgo(info.previous_download.timestamp).toUpperCase()}</span>
                  {info.previous_download.exists ? (
                    <>
                      <button type="button" className="ar-link-btn" onClick={openPreviousDownload}>OPEN</button>
                      <button type="button" className="ar-link-btn" onClick={showPreviousDownload}>SHOW IN FOLDER</button>
                    </>
                  ) : <span className="ar-micro">file moved or deleted since</span>}
                </div>
              )}
              {info.from_list && (
                <div className="ar-ticket-note" data-tour="feed-from-list" title={info.from_list.url}>
                  <span className="ar-stamp-tag ink">{info.from_list.mix ? 'FROM A YOUTUBE MIX' : 'FROM A PLAYLIST'}</span>
                  <span className="ar-micro">just this video</span>
                  <button type="button" className="ar-link-btn" onClick={analyzeWholeList}>
                    {info.from_list.mix ? 'THE WHOLE MIX' : 'THE WHOLE PLAYLIST'}
                  </button>
                </div>
              )}
              <div className="ar-ticket-specs">
                <div><span className="ar-micro">SOURCE</span><b>{info.platform || 'URL'}</b></div>
                {info.is_playlist && (
                  <div title="Items left to download, and their total length (where the site says)">
                    <span className="ar-micro">ROSTER</span>
                    <b>{playlistItems ? playlistItems.length : info.playlist_count}{playlistTotalSecs > 0 && <small> · {fmtDuration(playlistTotalSecs)}</small>}</b>
                  </div>
                )}
                {estimatedBytes ? (
                  <div className={'ar-ticket-size' + (wontFit ? ' warn' : '')}
                    title={wontFit ? 'Only ' + fmtBytes(diskFree) + ' free on the download drive' : 'Estimated from the formats the site offers'}>
                    <span className="ar-micro">FILE ≈</span>
                    <b>{fmtBytes(estimatedBytes)}{wontFit ? <small> · WON'T FIT</small> : null}</b>
                    {diskFree ? <Ruler value={estimatedBytes / diskFree} width={150} warn={wontFit} /> : null}
                    {diskFree ? <span className="ar-micro">OF {fmtBytes(diskFree)} FREE</span> : null}
                  </div>
                ) : null}
              </div>
            </div>
            <div className="ar-ticket-actions">
              <button type="button" className="ar-key accent big" onClick={handleDownload}
                disabled={(isDownloading && !scheduleLater) || submitting}>
                <span className="ar-key-in">
                  <span className="ar-key-stack">
                    <b>{submitting ? 'STARTING…' : scheduleLater ? '⏾ AT ' + scheduleStart : isDownloading ? 'ACTIVE…' : 'DOWNLOAD'}</b>
                  </span>
                  <Chevrons running={submitting} />
                </span>
              </button>
              <div className="ar-ticket-minor">
                <Slant as="button" type="button" on={scheduleLater} onClick={() => setScheduleLater(v => !v)}
                  title={'Queue it to start at ' + scheduleStart + ' (Config → Behavior)'}>⏾ LATER{scheduleLater ? ' ✓' : ''}</Slant>
                <Slant as="button" type="button" onClick={handleAnalyze} disabled={analyzing || isDownloading} title="Re-analyze URL">↺ RESCAN</Slant>
              </div>
            </div>
          </section>
        ) : !searchResults && (
          <section className="ar-slot" data-tour="feed-info">
            <span className="ar-slot-no">02</span>
            <div>
              <div className="ar-slot-title">RECRUIT SLOT — EMPTY</div>
              <div className="ar-micro">PASTE A LINK, OR TYPE WORDS TO SEARCH YOUTUBE. THE VIDEO APPEARS HERE.</div>
            </div>
          </section>
        )}

        {/* 03 LOADOUT (the options) */}
        <section className="ar-sec">
          <div className="ar-loadout-bar">
            <button type="button" className={'ar-key line' + (optsOpen ? ' on' : '')} data-tour="feed-options-btn"
              aria-expanded={optsOpen} onClick={() => setOptsOpen(o => !o)}>
              <span className="ar-key-in">03 · LOADOUT <span lang="ja" className="ar-jp">装備</span> {optsOpen ? '▴' : '▾'}</span>
            </button>
            <span className="ar-micro ar-loadout-sum">{loadout}{extras ? ` · ${extras} EXTRA${extras > 1 ? 'S' : ''}` : ''}{chosenChapters.length ? ` · ${chosenChapters.length} CHAPTERS` : ''}</span>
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
                    ) : (
                      <Slant as="button" type="button" title="Save current options as a preset" onClick={() => setSavingPreset(true)}>+ SAVE CURRENT</Slant>
                    )}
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
                {mode === 'video' ? (
                  <>
                    <Choice label="QUALITY" items={QUALITIES.map(q => [q, q.toUpperCase()])} value={quality} onChange={setQuality} />
                    <Choice label="CONTAINER" items={CONTAINERS.map(c => [c, c.toUpperCase()])} value={container} onChange={setContainer} />
                  </>
                ) : (
                  <>
                    <Choice label="FORMAT" items={AUDIO_FORMATS.map(f => [f, f.toUpperCase()])} value={audioFmt} onChange={setAudioFmt} />
                    <Choice label="BITRATE" items={AUDIO_QUALITIES} value={audioQuality} onChange={setAudioQuality}
                      off={LOSSLESS_AUDIO.includes(audioFmt)}
                      title={LOSSLESS_AUDIO.includes(audioFmt) ? audioFmt.toUpperCase() + ' is lossless: bitrate does not apply' : 'Target bitrate of the converted file'} />
                  </>
                )}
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
        </section>

        {/* 04 SAVE TO */}
        <section className="ar-sec ar-saveto" data-tour="feed-save-to">
          <span className="ar-row-label">04 · SAVE TO <span lang="ja" className="ar-jp">保存先</span></span>
          <FolderInput value={downloadPath} onChange={setDownloadPath} recent={config.recent_output_dirs}
            placeholder={'Default — ' + (config.output_dir || 'set in Config') + ((config.recent_output_dirs || []).length ? '   (↑ recent folders)' : '')}
            onBrowse={browseDownloadPath} />
        </section>

        {/* 05 ROSTER */}
        <section className="ar-sec ar-roster">
          <div className="ar-sec-head">
            <LabelBlock n="05" label="ROSTER" jp="待機" />
            <div className="ar-roster-tabs" role="tablist">
              <button type="button" role="tab" aria-selected={feedQTab === 'pending'} className={'ar-rtab' + (feedQTab === 'pending' ? ' on' : '')} onClick={() => setFeedQTab('pending')}>
                <span className="ar-key-in">PENDING <b>{pending}</b></span>
              </button>
              <button type="button" role="tab" aria-selected={feedQTab === 'completed'} className={'ar-rtab' + (feedQTab === 'completed' ? ' on' : '')} onClick={() => setFeedQTab('completed')}>
                <span className="ar-key-in">COMPLETED <b>{done}</b></span>
              </button>
            </div>
            {feedQTab === 'completed' && done > 0 && onClearCompleted && (
              <button type="button" className="ar-link-btn danger" onClick={onClearCompleted}>CLEAR ✕</button>
            )}
            {url && <button type="button" className="ar-link-btn" title="Refresh the list" onClick={refreshPlaylistItems}>↻ REFRESH</button>}
          </div>
          {feedQTab === 'pending' ? (
            pending > 0 ? (
              <div className="ar-roster-body">
                <SyncBanner plan={syncPlan} label={syncJobLabel} />
                <PendingList items={playlistItems} setItems={setPlaylistItems} jobId={playlistJobId}
                  showNotif={showNotif} maxHeight={320}
                  skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} />
              </div>
            ) : (syncPlan || syncJobLabel) ? (
              <SyncBanner plan={syncPlan} label={syncJobLabel} />
            ) : fetchingItems ? (
              <div className="ar-empty-line"><Chevrons running /> FETCHING PLAYLIST ITEMS…</div>
            ) : (
              <div className="ar-empty-line">
                NOTHING WAITING.
                <button type="button" className="ar-link-btn" onClick={() => switchPage('queue')}>VIEW QUEUE →</button>
              </div>
            )
          ) : (
            <ol className="ar-done-list">
              {(completedItems || []).slice(0, 12).map((item, i) => (
                <li key={i} className="ar-done">
                  <span className="ar-done-no">{String(i + 1).padStart(2, '0')}</span>
                  {item.thumbnail
                    ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />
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
        </section>
      </div>

      {vaultLinkPrompt && (
        <VaultLinkPromptModal info={info} url={url} config={config} opts={currentOpts()}
          onClose={closeVaultLinkPrompt} onJustDownload={promptJustDownload}
          onLinkAndDownload={promptLinkAndDownload} showNotif={showNotif} />
      )}
    </div>
  );
}

// A row of slanted choices (quality, container, format, bitrate)
function Choice({ label, items, value, onChange, off = false, title }) {
  return (
    <div className="ar-row" title={title}>
      <span className="ar-row-label">{label}</span>
      <div className={'ar-row-items' + (off ? ' off' : '')} role="radiogroup" aria-label={label}>
        {items.map(([v, text]) => (
          <button key={v} type="button" role="radio" aria-checked={value === v}
            className={'ar-choice' + (value === v ? ' on' : '')} onClick={() => onChange(v)}>
            <span className="ar-key-in">{text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

// The download in progress: what, how far, how fast; pause / cancel; the pipeline stages
function ActiveBlock({ dlState, info, mode, audioFmt, container, quality, toggles, isPaused, onPause, onResume,
  handleCancel, pipelineStage, pct, playlistTotalCount, playlistCompletedCount }) {
  const thumb = dlState.current_item_thumb || (info && info.thumbnail);
  return (
    <section className={'ar-active' + (isPaused ? ' paused' : '')} data-tour="feed-progress">
      <div className="ar-sec-head">
        <LabelBlock n="!" label={isPaused ? 'ON HOLD' : 'NOW DOWNLOADING'} jp="取得中" />
        <span className="ar-micro">
          {playlistTotalCount > 1 ? `${playlistCompletedCount + 1} / ${playlistTotalCount}` : isPaused ? 'PAUSED' : 'DOWNLOADING'}
        </span>
      </div>
      <div className="ar-active-row">
        {thumb ? <img className="ar-active-thumb" src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} />
          : <span className="ar-thumb-ph ar-active-thumb" aria-hidden="true">▶</span>}
        <div className="ar-active-text">
          {info && info.is_playlist && dlState.current_item_title && (
            <div className="ar-micro">FROM · {(info.title || '').toUpperCase().slice(0, 40)}</div>
          )}
          <div className="ar-active-title">{dlState.current_item_title || (info && info.title) || dlState.filename || 'Downloading…'}</div>
          <div className="ar-micro">
            {[mode === 'audio' ? audioFmt.toUpperCase() : container.toUpperCase(), mode !== 'audio' ? quality.toUpperCase() : null,
              toggles.sponsorblock ? 'SPONSORBLOCK' : null, info && info.platform].filter(Boolean).join(' · ')}
          </div>
        </div>
        <div className="ar-active-pct">{isPaused ? 'PAUSED' : pct.toFixed(1) + '%'}</div>
      </div>
      <div className="ar-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
        <span className="ar-bar-fill" style={{ transform: `scaleX(${Math.max(0, Math.min(1, pct / 100))})` }} />
        <span className="ar-bar-ticks" aria-hidden="true" />
      </div>
      <div className="ar-active-meta">
        <span>{fmtBytes(dlState.downloaded)} / <b>{fmtBytes(dlState.total)}</b></span>
        <span>↓ <b>{fmtSpeed(dlState.speed)}</b></span>
        <span>ETA <b>{fmtEta(dlState.eta)}</b></span>
        <span className="ar-active-keys">
          {isPaused
            ? <Slant as="button" type="button" on onClick={onResume}>▶ RESUME</Slant>
            : <Slant as="button" type="button" onClick={onPause}>⏸ PAUSE</Slant>}
          <Slant as="button" type="button" className="danger" onClick={handleCancel}>CANCEL</Slant>
        </span>
      </div>
      <Pipeline stage={pipelineStage} />
    </section>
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
    <section className="ar-sec ar-search">
      <div className="ar-sec-head">
        <LabelBlock n="?" label="SEARCH" />
        <span className="ar-search-q">"{results.query}"</span>
        <span className="ar-micro">{chosen.length ? chosen.length + ' TICKED' : results.items.length + ' RESULTS'}</span>
        {chosen.length > 0 && (
          <button type="button" className="ar-key accent" data-tour="search-pick-many"
            title="Put the ticked videos in one list, then DOWNLOAD them with the options below"
            onClick={() => onPickMany(chosen)}><span className="ar-key-in">LIST {chosen.length} ›</span></button>
        )}
        <button type="button" className="ar-link-btn" title="Close the results" onClick={onClear}>CLEAR ✕</button>
      </div>
      <ol className="ar-results">
        {results.items.map((item, i) => {
          const picked = info && (info.webpage_url === item.url || info.id === item.id);
          return (
            <li key={item.url || item.idx} className={'ar-result' + (picked ? ' picked' : '')} title="Analyze this one"
              onClick={() => onPick(item)}>
              <span className={'ar-check' + (ticked.has(item.url) ? ' on' : '')} role="checkbox"
                aria-checked={ticked.has(item.url)} title="Tick to download several" onClick={e => tick(e, item.url)} />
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
    </section>
  );
}
