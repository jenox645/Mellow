// Theme Studio's Feed: the INTAKE (gui/themes/studio/DIRECTION.md). The link is set like a headline on a
// heavy rule; an analyzed video becomes a spread (the picture on seven columns, the title and a spec table
// beside it); the options are typeset choice lists (the chosen one in ink with a blue dot); the queue is a
// numbered list. The logic is useFeedPage (pages/feed-logic.js); this view only draws it.
'use strict';

import { fmtBytes, fmtCount, fmtDuration, fmtEta, fmtSpeed, isLinkLike, timeAgo } from '../../lib/util.js';
import { FileActions, FolderInput, FormatToggles, Pipeline, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { VaultLinkPromptModal } from '../../components/vault-modals.jsx';
import { AUDIO_FORMATS, AUDIO_QUALITIES, CONTAINERS, LOSSLESS_AUDIO, QUALITIES } from '../../lib/constants.js';
import { Dot, Fig, LevelMeter, LineArt, Readout, Rule, SectionHead, Timeline } from './ornaments.jsx';

const QLABEL = { best: 'Best', '4k': '4K' };

export function StudioFeedView({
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
  const linkLike = isLinkLike(url) || !url.trim();
  const pct = dlState && dlState.pct != null ? Number(dlState.pct) || 0 : 0;
  const pending = playlistItems ? playlistItems.length : 0;
  const done = completedItems ? completedItems.length : 0;
  const bitrate = LOSSLESS_AUDIO.includes(audioFmt) ? 'lossless' : (AUDIO_QUALITIES.find(q => q[0] === audioQuality) || ['', 'BEST'])[1];

  return (
    <div className="content active st-page st-feed">
      {/* THE LINK, set like a headline */}
      <section className="st-link-sec">
        <div className="st-kicker">
          <span>Link</span>
          <span className="st-kicker-hint">Enter: {!url.trim() ? 'paste' : !info && !analyzing ? (isLinkLike(url) ? 'analyze' : 'search') : 'download'}</span>
        </div>
        <div className="st-link" data-tour="feed-url">
          <input className="st-link-input url-input" type="text" value={url} spellCheck={false} aria-label="Link or search words"
            onChange={e => setUrl(e.target.value)} onKeyDown={handleUrlKeyDown}
            placeholder="Paste a link (YouTube or any supported site) — or type words to search YouTube" />
          {!info && (
            <button type="button" className="st-btn ink" onClick={handleAnalyze} disabled={analyzing}>
              {linkLike ? (analyzing ? 'Analyzing…' : 'Analyze ↵') : (analyzing ? 'Searching…' : 'Search ↵')}
            </button>
          )}
        </div>
        <Rule weight={2} />
        <div className="st-link-tools">
          <button type="button" className="st-text-btn" data-tour="feed-paste" onClick={handlePaste}>Paste</button>
          <button type="button" className="st-text-btn" data-tour="feed-import" onClick={handleImportFile} title="Import URLs from a .txt file">Import a list…</button>
          {importedFileName && <span className="st-note">↑ {importedFileName} · {importedUrls ? importedUrls.length : 0} links</span>}
          {analyzeSlow && <span className="st-note warn">Still analyzing — big playlists take a while. If it never finishes, try Config → Network → Force IPv4.</span>}
        </div>
      </section>

      {/* NOW DOWNLOADING */}
      {isDownloading && dlState && (
        <section className={'st-now' + (isPaused ? ' paused' : '')} data-tour="feed-progress">
          <div className="st-now-fig"><b>{isPaused ? '❚❚' : Math.round(pct)}</b>{!isPaused && <small>%</small>}</div>
          <div className="st-now-body">
            <div className="st-kicker"><span>{isPaused ? 'Paused' : 'Downloading'}</span>
              {playlistTotalCount > 1 && <span>{playlistCompletedCount + 1} of {playlistTotalCount}</span>}</div>
            <div className="st-now-title">{dlState.current_item_title || (info && info.title) || dlState.filename || 'Downloading…'}</div>
            <Timeline value={pct / 100} />
            <div className="st-now-meta">
              <Readout value={fmtSpeed(dlState.speed)} label="SPEED" />
              <LevelMeter value={Math.min(1, (dlState.speed || 0) / 2e7)} bars={10} />
              <Readout value={fmtEta(dlState.eta)} label="ETA" />
              {dlState.total ? <span className="st-now-bytes">{fmtBytes(dlState.downloaded)} of {fmtBytes(dlState.total)}</span> : null}
              <span className="st-now-keys">
                {isPaused ? <button type="button" className="st-btn" onClick={onResume}>▶ Resume</button>
                  : <button type="button" className="st-btn" onClick={onPause}>❚❚ Pause</button>}
                <button type="button" className="st-btn danger" onClick={handleCancel}>Cancel</button>
              </span>
            </div>
            <Pipeline stage={pipelineStage} />
          </div>
        </section>
      )}
      {isDownloading && dlState && dlState.library_id && info && <p className="st-note">A sync is running — the analysis below waits its turn.</p>}

      {searchResults && <SearchList results={searchResults} info={info} onClear={clearSearch} onPick={pickSearchResult} onPickMany={pickMany} />}

      {/* THE SPREAD */}
      {info ? (
        <section className="st-spread" data-tour="feed-info">
          <figure className="st-spread-pic">
            {info.thumbnail ? <img src={info.thumbnail} alt="" /> : <span className="st-pic-none" aria-hidden="true">▶</span>}
            <figcaption><Fig n={1}>{info.is_playlist ? 'Playlist' : 'Thumbnail'}{info.duration ? ' · ' + fmtDuration(info.duration) : ''}</Fig></figcaption>
          </figure>
          <div className="st-spread-text">
            <div className="st-kicker"><span>{[info.is_playlist ? 'Playlist' : 'Video', info.platform, info.uploader].filter(Boolean).join(' · ')}</span></div>
            {!info.is_playlist && info.file_name ? (
              <div className="st-title info-title-edit" data-tour="feed-file-name" title={'Click to rename the file before DOWNLOAD (video: ' + (info.title || '') + ')'}>
                <span className="info-title-field" data-value={(fileName ?? info.file_name) || info.file_name}>
                  <input className="info-title-input" aria-label="File name" spellCheck={false} size={1}
                    value={fileName ?? info.file_name} placeholder={info.file_name} onChange={e => setFileName(e.target.value)}
                    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setFileName(null); e.currentTarget.blur(); } }} />
                </span>
                <span className="st-title-ext">{chosenChapters.length ? ' - 01 …' : ''}.{fileExt}</span>
                {fileName !== null && fileName !== info.file_name
                  ? <button type="button" className="st-text-btn" title="Back to the name Config's file name template gives" onClick={() => setFileName(null)}>↺</button>
                  : <span className="st-title-pen" aria-hidden="true">✎</span>}
              </div>
            ) : <div className="st-title">{info.title || 'Unknown Title'}</div>}
            {info.previous_download && (
              <p className="st-note good" title={info.previous_download.file_path || ''}>
                Already downloaded {timeAgo(info.previous_download.timestamp)}.{' '}
                {info.previous_download.exists ? (<>
                  <button type="button" className="st-text-btn" onClick={openPreviousDownload}>Open</button>{' · '}
                  <button type="button" className="st-text-btn" onClick={showPreviousDownload}>Show in folder</button>
                </>) : 'The file was moved or deleted since.'}
              </p>
            )}
            {info.from_list && (
              <p className="st-note" data-tour="feed-from-list" title={info.from_list.url}>
                From a {info.from_list.mix ? 'YouTube Mix' : 'playlist'}: just this video.{' '}
                <button type="button" className="st-text-btn" onClick={analyzeWholeList}>{info.from_list.mix ? 'The whole Mix' : 'The whole playlist'}</button>
              </p>
            )}
            <dl className="st-spec">
              <dt>Format</dt><dd>{mode === 'video' ? container.toUpperCase() + ' · ' + (QLABEL[quality] || quality) : audioFmt.toUpperCase() + ' · ' + bitrate}</dd>
              {info.is_playlist && <><dt>Items</dt><dd title="Items left to download, and their total length (where the site says)">{pending || info.playlist_count}{playlistTotalSecs > 0 ? ' · ' + fmtDuration(playlistTotalSecs) : ''}</dd></>}
              {estimatedBytes ? <><dt>Size</dt><dd className={'big' + (wontFit ? ' bad' : '')} title={wontFit ? 'Only ' + fmtBytes(diskFree) + ' free on the download drive' : 'Estimated from the formats the site offers'}>≈ {fmtBytes(estimatedBytes)}{wontFit ? ' — won\'t fit' : ''}</dd></> : null}
              {diskFree ? <><dt>Free disk</dt><dd>{fmtBytes(diskFree)}{estimatedBytes ? ' · this takes ' + Math.max(0.1, Math.round((estimatedBytes / diskFree) * 1000) / 10) + ' %' : ''}</dd></> : null}
              {videoChapters.length > 0 && <><dt>Chapters</dt><dd>{videoChapters.length}{chosenChapters.length ? ' · ' + chosenChapters.length + ' chosen' : ''}</dd></>}
            </dl>
            <div className="st-spread-go">
              <button type="button" className="st-text-btn" onClick={() => setScheduleLater(v => !v)} title={'Queue it to start at ' + scheduleStart + ' (Config → Behavior)'}>
                <Dot on={scheduleLater} /> Later, at {scheduleStart}
              </button>
              <button type="button" className="st-text-btn" onClick={handleAnalyze} disabled={analyzing || isDownloading} title="Re-analyze URL">↺ Rescan</button>
              <button type="button" className="st-btn blue big" onClick={handleDownload} disabled={(isDownloading && !scheduleLater) || submitting}>
                {submitting ? 'Starting…' : scheduleLater ? '⏾ At ' + scheduleStart : isDownloading ? 'Active…' : 'Download ↓'}
              </button>
            </div>
          </div>
        </section>
      ) : !searchResults && (
        <section className="st-blank" data-tour="feed-info">
          <LineArt name="sleeping" height={260} className="st-blank-art" />
          <div>
            <div className="st-blank-title">Nothing on the sheet yet.</div>
            <p className="st-blank-text">Paste a link above, or type words to search YouTube. The video is laid out here before anything downloads.</p>
          </div>
        </section>
      )}

      {/* OPTIONS: typeset choice lists */}
      <section className="st-opts-sec">
        <button type="button" className="st-fold" data-tour="feed-options-btn" aria-expanded={optsOpen} onClick={() => setOptsOpen(o => !o)}>
          <span>Options</span><em>{mode === 'video' ? 'Video · ' + (QLABEL[quality] || quality) + ' · ' + container.toUpperCase() : 'Audio · ' + audioFmt.toUpperCase() + ' · ' + bitrate}</em>
          <i aria-hidden="true">{optsOpen ? '−' : '+'}</i>
        </button>
        <div className={'st-opts' + (optsOpen ? ' open' : '')} data-tour="feed-options">
          {optsOpen && (
            <>
              <Choices label="Mode" items={[['video', 'Video'], ['audio', 'Audio only']]} value={mode} onChange={setMode} />
              {mode === 'video' ? (
                <>
                  <Choices label="Quality" items={QUALITIES.map(q => [q, QLABEL[q] || q])} value={quality} onChange={setQuality} />
                  <Choices label="Container" items={CONTAINERS.map(c => [c, c.toUpperCase()])} value={container} onChange={setContainer} />
                </>
              ) : (
                <>
                  <Choices label="Format" items={AUDIO_FORMATS.map(f => [f, f.toUpperCase()])} value={audioFmt} onChange={setAudioFmt} />
                  <Choices label="Bitrate" items={AUDIO_QUALITIES} value={audioQuality} onChange={setAudioQuality} off={LOSSLESS_AUDIO.includes(audioFmt)} />
                </>
              )}
              <div className="st-choice" data-tour="feed-toggles">
                <span className="st-choice-l">Extras</span>
                <FormatToggles values={toggles} onChange={setToggle} media={mode} hints={{
                  embed_subs: 'Embedded in the video — languages: ' + (config.sub_langs || 'en') + (config.keep_sub_files ? ', also kept as .srt files' : '') + ' (Config → Download Defaults)',
                }} />
              </div>
              <div className="st-choice" data-tour="feed-presets">
                <span className="st-choice-l">Presets</span>
                <div className="st-choice-items">
                  {(config.download_presets || []).map(p => (
                    <span key={p.name} className="st-preset">
                      <button type="button" className="st-text-btn" title={'Apply "' + p.name + '"'} onClick={() => applyPreset(p)}>{p.name}</button>
                      <button type="button" className="st-x" title="Delete preset" onClick={() => deletePreset(p.name)}>×</button>
                    </span>
                  ))}
                  {savingPreset ? (
                    <input className="st-field" autoFocus placeholder="Preset name…" value={presetName} onChange={e => setPresetName(e.target.value)} onBlur={cancelPreset}
                      onKeyDown={e => { if (e.key === 'Enter') savePreset(); if (e.key === 'Escape') cancelPreset(); }} />
                  ) : <button type="button" className="st-text-btn" onClick={() => setSavingPreset(true)}>+ Save these</button>}
                </div>
              </div>
              {videoChapters.length > 0 && (
                <div className="st-choice">
                  <button type="button" className="st-choice-l st-text-btn" aria-expanded={chaptersOpen} onClick={() => setChaptersOpen(o => !o)}>Chapters {chaptersOpen ? '−' : '+'}</button>
                  {chaptersOpen && (
                    <div className="st-chapters">
                      <p className="st-note">Each chosen chapter is saved as its own file (clip start/end is ignored). <button type="button" className="st-text-btn" onClick={chooseAllChapters}>All</button> · <button type="button" className="st-text-btn" onClick={chooseNoChapters}>None</button></p>
                      <ol>
                        {videoChapters.map(c => (
                          <li key={c.index}><label>
                            <input type="checkbox" checked={chapterSel.has(c.index)} onChange={() => toggleChapter(c.index)} />
                            <span className="st-ch-time">{fmtDuration(c.start)}–{fmtDuration(c.end)}</span>{c.title}
                          </label></li>
                        ))}
                      </ol>
                    </div>
                  )}
                </div>
              )}
              <div className="st-choice" data-tour="feed-advanced">
                <button type="button" className="st-choice-l st-text-btn" data-tour="feed-advanced-toggle" aria-expanded={advOpen} onClick={() => setAdvOpen(o => !o)}>Advanced {advOpen ? '−' : '+'}</button>
                <div className={'st-adv' + (advOpen ? ' open' : '')} data-tour="feed-advanced-body">
                  <label><span>Clip start</span><input className="st-field" value={startTime} onChange={e => setStartTime(e.target.value)} placeholder="00:01:30" /></label>
                  <label><span>Clip end</span><input className="st-field" value={endTime} onChange={e => setEndTime(e.target.value)} placeholder="00:03:00" /></label>
                  <label className="wide"><span>Custom format</span><input className="st-field" value={customFmt} onChange={e => setCustomFmt(e.target.value)} placeholder="bv[height<=1080]+ba/best" /></label>
                </div>
              </div>
            </>
          )}
        </div>
      </section>

      <section className="st-choice st-saveto" data-tour="feed-save-to">
        <span className="st-choice-l">Save to</span>
        <FolderInput value={downloadPath} onChange={setDownloadPath} recent={config.recent_output_dirs}
          placeholder={'Default — ' + (config.output_dir || 'set in Config') + ((config.recent_output_dirs || []).length ? '   (↑ recent folders)' : '')}
          onBrowse={browseDownloadPath} />
      </section>

      {/* THE QUEUE */}
      <section className="st-queue-sec">
        <SectionHead n="§" title={feedQTab === 'pending' ? 'Waiting' : 'Done'} aside={
          <span className="st-tabs">
            <button type="button" className={'st-tab' + (feedQTab === 'pending' ? ' on' : '')} onClick={() => setFeedQTab('pending')}>Waiting {pending}</button>
            <button type="button" className={'st-tab' + (feedQTab === 'completed' ? ' on' : '')} onClick={() => setFeedQTab('completed')}>Done {done}</button>
            {feedQTab === 'completed' && done > 0 && onClearCompleted && <button type="button" className="st-text-btn danger" onClick={onClearCompleted}>Clear</button>}
            {url && <button type="button" className="st-text-btn" onClick={refreshPlaylistItems}>Refresh</button>}
          </span>} />
        {feedQTab === 'pending' ? (
          pending > 0 ? (<><SyncBanner plan={syncPlan} label={syncJobLabel} />
            <PendingList items={playlistItems} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif} maxHeight={320}
              skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} /></>)
            : (syncPlan || syncJobLabel) ? <SyncBanner plan={syncPlan} label={syncJobLabel} />
            : fetchingItems ? <p className="st-note">Fetching the playlist's items…</p>
            : <p className="st-note">Nothing waiting. <button type="button" className="st-text-btn" onClick={() => switchPage('queue')}>The queue →</button></p>
        ) : (
          <ol className="st-list">
            {(completedItems || []).slice(0, 12).map((item, i) => (
              <li key={i}>
                <span className="st-list-n">{i + 1}</span>
                {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="st-pic-none small" aria-hidden="true">✓</span>}
                <span className="st-list-t">{item.title || 'Unknown'}</span>
                <span className="st-list-m">{item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}</span>
                <FileActions path={item.file_path} />
              </li>
            ))}
            {done === 0 && <li className="st-note">Nothing finished yet.</li>}
          </ol>
        )}
        <dl className="st-ledger">
          <div><dt>Records</dt><dd>{(stats.total_downloads || 0).toLocaleString()}</dd></div>
          <div><dt>Storage</dt><dd>{fmtBytes(stats.total_size_bytes || 0)}</dd></div>
          <div><dt>Sources</dt><dd>{(stats.by_platform || []).length}</dd></div>
          <div><dt>Library</dt><dd>{stats.library_playlists || 0}</dd></div>
        </dl>
      </section>

      {vaultLinkPrompt && (
        <VaultLinkPromptModal info={info} url={url} config={config} opts={currentOpts()} onClose={closeVaultLinkPrompt}
          onJustDownload={promptJustDownload} onLinkAndDownload={promptLinkAndDownload} showNotif={showNotif} />
      )}
    </div>
  );
}

// A typeset choice list: the chosen item in ink, bold, with a blue dot; the others grey
function Choices({ label, items, value, onChange, off = false }) {
  return (
    <div className="st-choice">
      <span className="st-choice-l">{label}</span>
      <div className={'st-choice-items' + (off ? ' off' : '')} role="radiogroup" aria-label={label}>
        {items.map(([v, text]) => (
          <button key={v} type="button" role="radio" aria-checked={value === v} className={'st-opt' + (value === v ? ' on' : '')} onClick={() => onChange(v)}>
            {value === v && <Dot />}{text}
          </button>
        ))}
      </div>
    </div>
  );
}

// YouTube search results as a numbered list
function SearchList({ results, info, onPick, onPickMany, onClear }) {
  const [ticked, setTicked] = React.useState(() => new Set());
  React.useEffect(() => { setTicked(new Set()); }, [results]);
  const tick = (e, key) => {
    e.stopPropagation();
    setTicked(prev => { const next = new Set(prev); if (next.has(key)) next.delete(key); else next.add(key); return next; });
  };
  const chosen = results.items.filter(i => ticked.has(i.url));
  return (
    <section className="st-search">
      <SectionHead n="?" title={'“' + results.query + '”'} aside={
        <span className="st-tabs">
          {chosen.length ? chosen.length + ' ticked' : results.items.length + ' results'}
          {chosen.length > 0 && <button type="button" className="st-btn blue" data-tour="search-pick-many" onClick={() => onPickMany(chosen)}>List {chosen.length} →</button>}
          <button type="button" className="st-text-btn" onClick={onClear}>Clear</button>
        </span>} />
      <ol className="st-list">
        {results.items.map((item, i) => {
          const picked = info && (info.webpage_url === item.url || info.id === item.id);
          return (
            <li key={item.url || item.idx} className={'st-list-pick' + (picked ? ' on' : '')} title="Analyze this one" onClick={() => onPick(item)}>
              <span className={'st-tick' + (ticked.has(item.url) ? ' on' : '')} role="checkbox" aria-checked={ticked.has(item.url)} title="Tick to download several" onClick={e => tick(e, item.url)} />
              <span className="st-list-n">{i + 1}</span>
              {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="st-pic-none small" aria-hidden="true">▶</span>}
              <span className="st-list-t">{item.title || item.url}</span>
              <span className="st-list-m">{[item.uploader, item.view_count != null ? fmtCount(item.view_count) + ' views' : null, item.duration ? fmtDuration(item.duration) : null].filter(Boolean).join(' · ')}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
