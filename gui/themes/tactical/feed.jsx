// Tactical's Feed: the INTAKE console. A command line takes the target, the loadout is always on the
// table (mode plates, a quality ruler, extras as lamp switches), the analyzed target is a dossier with
// a fact grid, and the right column is one transfer instrument (ring gauge, readouts, speed trace,
// pipeline nodes, the destination disk) that stands by with Mellow asleep. It draws what useFeedPage
// returns (gui/pages/feed-logic.js) and calls only its handlers; no API here.
'use strict';

import { fmtAmount, fmtBytes, fmtDuration, fmtEta, fmtPct, fmtSpeed, isLinkLike, pctSign, qualityName, timeAgo } from '../../lib/util.js';
import { dateLocale, t, tp } from '../../lib/i18n.js';
import { togglesFor } from '../../lib/formats.js';
import { syncName } from '../../lib/downloads.js';
import {
  AUDIO_FORMATS, AUDIO_QUALITIES, CONTAINERS, LOSSLESS_AUDIO, QUALITIES, TACTICAL_SPEED_TRACE_SAMPLES as SPEED_SAMPLES,
} from '../../lib/constants.js';
import { FileActions, FolderInput, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { VaultLinkPromptModal } from '../../components/vault-modals.jsx';
import { SearchResults } from '../../pages/feed.jsx';
import { Brackets, Caption, Hatch, LabelBlock, Node, Reg, RingGauge, Ruler, ScanLine, SegBar, Spark } from './ornaments.jsx';

const STEPS = ['fetch', 'meta', 'dl', 'merge', 'index', 'db'];
const qualityStops = () => QUALITIES.slice().reverse().map(q => ({ key: q, label: qualityName(q) }));
const bitrateStops = () => AUDIO_QUALITIES.slice().reverse().map(([key, label]) => ({ key, label: key === 'best' ? qualityName(key) : label }));

// The page head every Tactical page shares: an outlined index numeral, the section's name, a rule
export function PageHead({ num, kicker, title, jp, children }) {
  return (
    <div className="tx-head">
      <span className="tx-head-num" aria-hidden="true">{num}</span>
      <div className="tx-head-sub">
        <span className="tx-micro">{kicker}</span>
        <span className="tx-head-title">{title}</span>
      </div>
      {jp && <span className="tx-head-jp">{jp}</span>}
      <svg className="tx-head-rule" aria-hidden="true" preserveAspectRatio="none">
        <line className="tx-draw" x1="0" y1="11.5" x2="100%" y2="11.5" pathLength="1" />
      </svg>
      <div className="tx-head-side">{children}</div>
    </div>
  );
}

// The last samples of the download's speed: the trace the transfer column draws
export function useSpeedTrace(dlState, live) {
  const [samples, setSamples] = React.useState([]);
  React.useEffect(() => {
    if (!live) return;
    const v = (dlState && dlState.speed) || 0;
    setSamples(s => s.concat(v).slice(-SPEED_SAMPLES));
  }, [dlState, live]);
  return live ? samples : [];
}

export function TacticalFeedView({
  url, setUrl, handleUrlKeyDown, handleAnalyze, stopAnalyze, analyzing, analyzeSlow, handlePaste, handleImportFile, importedUrls,
  importedFileName, downloadPath, setDownloadPath, browseDownloadPath, config, advOpen, setAdvOpen, mode, setMode,
  quality, setQuality, container, setContainer, audioFmt, setAudioFmt, audioQuality, setAudioQuality, toggles,
  setToggle, startTime, setStartTime, endTime, setEndTime, customFmt, setCustomFmt, savingPreset, setSavingPreset,
  presetName, setPresetName, savePreset, cancelPreset, applyPreset, deletePreset, currentOpts, videoChapters,
  chaptersOpen, setChaptersOpen, chapterSel, chosenChapters, toggleChapter, chooseAllChapters, chooseNoChapters,
  info, fetchingItems, fileName, setFileName, fileExt, estimatedBytes, wontFit, diskFree, playlistTotalSecs,
  qualityLabel, qualityNote, openPreviousDownload, showPreviousDownload, analyzeWholeList, refreshPlaylistItems, handleDownload, submitting,
  isDownloading, scheduleLater, setScheduleLater, scheduleStart, handleCancel, pipelineStage, searchResults,
  pickSearchResult, pickMany, clearSearch, feedQTab, setFeedQTab, vaultLinkPrompt, closeVaultLinkPrompt,
  promptJustDownload, promptLinkAndDownload, dlState, stats, showNotif, playlistItems, setPlaylistItems,
  completedItems, failedItems, playlistTotalCount, playlistCompletedCount, isPaused, syncJobLabel, syncPlan, playlistJobId,
  onPause, onResume, onClearCompleted,
}) {
  const live = !!(isDownloading && dlState);
  const trace = useSpeedTrace(dlState, live && !isPaused);
  const lossless = LOSSLESS_AUDIO.includes(audioFmt);
  const fmtLabel = mode === 'audio' ? audioFmt.toUpperCase() : container.toUpperCase();
  const pending = playlistItems ? playlistItems.length : 0;
  const done = completedItems ? completedItems.length : 0;
  const hasRoster = pending > 0 || done > 0 || !!syncPlan || !!syncJobLabel || fetchingItems;
  const enterDoes = !url.trim() ? t('tactical.feed.enterPaste') : !info && !analyzing ? (isLinkLike(url) ? t('tactical.feed.enterAnalyze') : t('tactical.feed.enterSearch')) : t('tactical.feed.enterDownload');

  return (
    <div className="content active">
      <div className="tx-page">
        <PageHead num="01" kicker={t('tactical.feed.kicker')} title={t('tactical.feed.title')} jp="取り込み">
          <span className="tx-micro">{t('tactical.feed.records', { count: (stats.total_downloads || 0).toLocaleString(dateLocale()) })}</span>
          <Reg />
          <span className="tx-micro">{t('tactical.feed.queueCount', { count: pending })}</span>
        </PageHead>

        <div className="tf">
          <div className="tf-main">
            {/* A — the target: one command line */}
            <div className="tx-block tf-target tx-bracketed">
              <Brackets />
              <Caption num="A" title={t('tactical.feed.target')} jp="対象">
                <div className="tx-menu">
                  <button type="button" data-tour="feed-paste" onClick={handlePaste}>{t('tactical.feed.paste')}</button>
                  <button type="button" data-tour="feed-import" onClick={handleImportFile} title={t('tactical.feed.importHint')}>{t('tactical.feed.import')}</button>
                </div>
              </Caption>
              <div className="tf-cmdline" data-tour="feed-url">
                <span className="tf-prompt" aria-hidden="true">{'>'}</span>
                <input className="tf-url" type="text" value={url} spellCheck={false}
                  aria-label={t('tactical.feed.urlLabel')}
                  onChange={e => setUrl(e.target.value)} onKeyDown={handleUrlKeyDown}
                  placeholder={t('feed.ingest.placeholder')} />
                {!info ? (
                  <button type="button" className="tx-btn go" onClick={handleAnalyze} disabled={analyzing}>
                    {isLinkLike(url) || !url.trim()
                      ? (analyzing ? t('tactical.feed.analyzing') : t('tactical.feed.analyze'))
                      : (analyzing ? t('tactical.feed.searching') : t('tactical.feed.search'))}
                  </button>
                ) : (
                  <button type="button" className="tx-btn" onClick={handleAnalyze} disabled={analyzing || isDownloading} title={t('tactical.feed.rescanHint')}>
                    {t('tactical.feed.rescan')}
                  </button>
                )}
              </div>
              <div className="tf-hint">
                <span className="tx-micro">↵ {enterDoes}</span>
                <span className="tx-micro">{t('tactical.feed.wordsSearch')}</span>
                {importedFileName && <span className="tx-micro hot">↑ {importedFileName} · {t('tactical.feed.urls', { count: importedUrls ? importedUrls.length : 0 })}</span>}
                {analyzeSlow && (
                  <>
                    <span className="tx-micro warn">{t('tactical.feed.slow')}</span>
                    <button type="button" className="tx-btn" onClick={stopAnalyze}>{t('tactical.feed.stop')}</button>
                  </>
                )}
              </div>
              <div className="tf-dest" data-tour="feed-save-to">
                <span className="tx-micro">{t('tactical.feed.dest')}</span>
                <FolderInput value={downloadPath} onChange={setDownloadPath} recent={config.recent_output_dirs}
                  placeholder={t('feed.saveTo.default', { folder: config.output_dir || t('feed.saveTo.unset') }) + ((config.recent_output_dirs || []).length ? t('feed.saveTo.recentHint') : '')}
                  onBrowse={browseDownloadPath} />
              </div>
            </div>

            {/* B — the loadout, always on the table */}
            <div className="tx-block tf-load" data-tour="feed-options">
              <Caption num="B" title={t('tactical.feed.loadout')} jp="装備" />
              <div className="tf-modes" role="radiogroup" aria-label={t('tactical.feed.whatToDownload')}>
                {[['video', 'VID', t('tactical.feed.video')], ['audio', 'AUD', t('tactical.feed.audioOnly')]].map(([m, big, cap]) => (
                  <button key={m} type="button" role="radio" aria-checked={mode === m}
                    className={'tf-mode' + (mode === m ? ' on' : '')} onClick={() => setMode(m)}>
                    <b>{big}</b><span>{cap}</span>
                  </button>
                ))}
              </div>
              {mode === 'video' ? (
                <>
                  <div className="tf-scale">
                    <span className="tx-micro">{t('tactical.feed.quality')}</span>
                    <Ruler stops={qualityStops()} value={quality} onPick={setQuality} label={t('tactical.feed.qualityLabel')} />
                  </div>
                  <div className="tf-pick">
                    <span className="tx-micro">{t('tactical.feed.container')}</span>
                    <div className="tx-segsel" role="radiogroup" aria-label={t('tactical.feed.containerLabel')}>
                      {CONTAINERS.map(c => (
                        <button key={c} type="button" role="radio" aria-checked={container === c}
                          className={container === c ? 'on' : ''} onClick={() => setContainer(c)}>{c}</button>
                      ))}
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <div className="tf-scale" title={lossless ? t('feed.options.lossless', { format: audioFmt.toUpperCase() }) : t('feed.options.bitrateHint')}>
                    <span className="tx-micro">{lossless ? t('tactical.feed.bitrateLossless') : t('tactical.feed.bitrate')}</span>
                    <Ruler stops={bitrateStops()} value={audioQuality} onPick={setAudioQuality} disabled={lossless} label={t('tactical.feed.bitrateLabel')} />
                  </div>
                  <div className="tf-pick">
                    <span className="tx-micro">{t('tactical.feed.format')}</span>
                    <div className="tx-segsel" role="radiogroup" aria-label={t('tactical.feed.audioFormat')}>
                      {AUDIO_FORMATS.map(f => (
                        <button key={f} type="button" role="radio" aria-checked={audioFmt === f}
                          className={audioFmt === f ? 'on' : ''} onClick={() => setAudioFmt(f)}>{f}</button>
                      ))}
                    </div>
                  </div>
                </>
              )}

              <div className="tf-toggles" data-tour="feed-toggles">
                {togglesFor(mode).map(o => {
                  const on = !!toggles[o.key];
                  const hint = o.key === 'embed_subs'
                    ? t('feed.options.subsHint', { langs: config.sub_langs || 'en', kept: config.keep_sub_files ? t('feed.options.subsKept') : '' })
                    : o.hint ? t('formats.hints.' + o.key) : undefined;
                  return (
                    <button key={o.key} type="button" role="switch" aria-checked={on} title={hint}
                      className={'tf-tog' + (on ? ' on' : '')} onClick={() => setToggle(o.key, !on)}>
                      <i aria-hidden="true" />{t('formats.toggles.' + o.key)}
                    </button>
                  );
                })}
              </div>

              <div className="tf-more" data-tour="feed-presets">
                <span className="tx-micro">{t('tactical.feed.presets')}</span>
                {(config.download_presets || []).map(p => (
                  <span key={p.name} className="tf-preset">
                    <button type="button" title={t('feed.presets.apply', { name: p.name })} onClick={() => applyPreset(p)}>{p.name.toUpperCase()}</button>
                    <button type="button" title={t('feed.presets.delete')} aria-label={t('tactical.feed.deletePresetOf', { name: p.name })} onClick={() => deletePreset(p.name)}>✕</button>
                  </span>
                ))}
                {savingPreset ? (
                  <input className="tf-input" style={{ width: 150 }} autoFocus placeholder={t('feed.presets.namePlaceholder')} value={presetName}
                    onChange={e => setPresetName(e.target.value)} onBlur={cancelPreset}
                    onKeyDown={e => { if (e.key === 'Enter') savePreset(); if (e.key === 'Escape') cancelPreset(); }} />
                ) : (
                  <span className="tf-preset"><button type="button" title={t('tactical.feed.savePreset')} onClick={() => setSavingPreset(true)}>{t('feed.presets.save')}</button></span>
                )}
                <div className="tx-menu" style={{ marginLeft: 'auto' }}>
                  {videoChapters.length > 0 && (
                    <button type="button" className={chosenChapters.length ? 'hot' : ''} onClick={() => setChaptersOpen(o => !o)}>
                      {t('tactical.feed.chapters', { count: videoChapters.length })}{chosenChapters.length ? ' · ' + t('tactical.feed.chaptersChosen', { count: chosenChapters.length }) : ''} {chaptersOpen ? '▾' : '▸'}
                    </button>
                  )}
                  <button type="button" data-tour="feed-advanced-toggle" onClick={() => setAdvOpen(o => !o)}>
                    {t('tactical.feed.extended')} {advOpen ? '▾' : '▸'}
                  </button>
                </div>
              </div>

              {videoChapters.length > 0 && (
                <div className={'tf-drawer' + (chaptersOpen ? ' open' : '')}>
                  <div className="tf-hint" style={{ marginTop: 0 }}>
                    <span className="tx-micro">{t('tactical.feed.chapterNote')}</span>
                    <div className="tx-menu" style={{ marginLeft: 'auto' }}>
                      <button type="button" onClick={chooseAllChapters}>{t('tactical.feed.all')}</button>
                      <button type="button" onClick={chooseNoChapters}>{t('tactical.feed.none')}</button>
                    </div>
                  </div>
                  <div className="tf-chapters">
                    {videoChapters.map(c => (
                      <label key={c.index} className="tf-chap">
                        <input type="checkbox" checked={chapterSel.has(c.index)} onChange={() => toggleChapter(c.index)} />
                        <span className="t">{fmtDuration(c.start)} – {fmtDuration(c.end)}</span>
                        <span>{c.title}</span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
              <div className={'tf-drawer' + (advOpen ? ' open' : '')} data-tour="feed-advanced">
                <div className={'tf-adv' + (advOpen ? ' open' : '')} data-tour="feed-advanced-body">
                  <label><span className="tx-micro">{t('feed.advanced.clipStart')}</span>
                    <input className="tf-input" value={startTime} onChange={e => setStartTime(e.target.value)} placeholder="00:01:30" /></label>
                  <label><span className="tx-micro">{t('feed.advanced.clipEnd')}</span>
                    <input className="tf-input" value={endTime} onChange={e => setEndTime(e.target.value)} placeholder="00:03:00" /></label>
                  <label><span className="tx-micro">{t('feed.advanced.customFormat')}</span>
                    <input className="tf-input" value={customFmt} onChange={e => setCustomFmt(e.target.value)} placeholder={'bv[height<=1080]+ba/best'} /></label>
                </div>
              </div>
            </div>

            {/* C — the analyzed target */}
            {info ? (
              <div className="tx-block tf-dossier" data-tour="feed-info">
                <div className="tf-thumb tx-bracketed">
                  <Brackets size={9} inset={-5} />
                  {info.thumbnail && <img src={info.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />}
                  <svg className="tf-cross" viewBox="0 0 256 144" preserveAspectRatio="none" aria-hidden="true">
                    <path d="M128 64v16M120 72h16" stroke="currentColor" strokeWidth="1" fill="none" />
                  </svg>
                  <span className="tf-fmt">{fmtLabel}</span>
                  {(info.duration || playlistTotalSecs > 0) && (
                    <LabelBlock className="dark sm" value={fmtDuration(info.duration || playlistTotalSecs)}
                      caption={info.is_playlist ? t('tactical.feed.items', { count: playlistItems ? playlistItems.length : info.playlist_count }) : t('tactical.feed.length')} />
                  )}
                </div>

                <div className="tf-dbody">
                  {!info.is_playlist && info.file_name ? (
                    <div className="info-title info-title-edit" data-tour="feed-file-name"
                      title={t('feed.info.renameHint', { title: info.title || '' })}>
                      <span className="info-title-field" data-value={(fileName ?? info.file_name) || info.file_name}>
                        <input className="info-title-input" aria-label={t('feed.info.fileName')} spellCheck={false} size={1}
                          value={fileName ?? info.file_name} placeholder={info.file_name}
                          onChange={e => setFileName(e.target.value)}
                          onKeyDown={e => {
                            if (e.key === 'Enter') e.currentTarget.blur();
                            if (e.key === 'Escape') { setFileName(null); e.currentTarget.blur(); }
                          }} />
                      </span>
                      <span className="info-filename-ext">{chosenChapters.length ? ' - 01 …' : ''}.{fileExt}</span>
                      {fileName !== null && fileName !== info.file_name ? (
                        <button className="info-filename-reset" title={t('feed.info.resetName')}
                          onClick={() => setFileName(null)}>↺</button>
                      ) : <span className="info-title-pen" aria-hidden="true">✎</span>}
                    </div>
                  ) : (
                    <div className="info-title">{info.title || t('feed.info.unknownTitle')}</div>
                  )}
                  <dl className="tf-facts">
                    <div><dt>{t('tactical.feed.source')}</dt><dd>{info.platform || 'URL'}</dd></div>
                    <div><dt>{t('tactical.feed.channel')}</dt><dd title={info.uploader || ''}>{info.uploader || '—'}</dd></div>
                    {info.is_playlist
                      ? <div><dt>{t('tactical.feed.itemsLabel')}</dt><dd>{t('tactical.feed.left', { count: playlistItems ? playlistItems.length : info.playlist_count })}</dd></div>
                      : <div><dt>{mode === 'audio' ? t('tactical.feed.format') : t('tactical.feed.quality')}</dt><dd title={mode === 'audio' ? undefined : qualityNote || undefined}>{mode === 'audio' ? audioFmt.toUpperCase() : qualityLabel}</dd></div>}
                    <div title={wontFit ? t('feed.info.onlyFree', { free: fmtBytes(diskFree) }) : t('feed.info.estimated')}>
                      <dt>{wontFit ? t('tactical.feed.wontFit') : t('tactical.feed.estSize')}</dt>
                      <dd className={wontFit ? 'err' : ''}>{estimatedBytes ? '≈ ' + fmtBytes(estimatedBytes) : '—'}</dd>
                    </div>
                  </dl>
                  {info.previous_download && (
                    <div className="tf-note" title={info.previous_download.file_path || ''}>
                      <span className="ok">{t('feed.info.already', { when: timeAgo(info.previous_download.timestamp).toUpperCase() })}</span>
                      {info.previous_download.exists ? (
                        <>
                          <span className="lnk" onClick={openPreviousDownload}>{t('feed.info.open')}</span>
                          <span className="lnk" onClick={showPreviousDownload}>{t('feed.info.showInFolder')}</span>
                        </>
                      ) : <span>{t('feed.info.gone')}</span>}
                    </div>
                  )}
                  {info.from_list && (
                    <div className="tf-note" data-tour="feed-from-list" title={info.from_list.url}>
                      <span className="amber">{info.from_list.mix ? t('feed.info.fromMix') : t('feed.info.fromPlaylist')}</span>
                      <span>{t('feed.info.justThis')}</span>
                      <span className="lnk" onClick={analyzeWholeList}>{info.from_list.mix ? t('feed.info.wholeMix') : t('feed.info.wholePlaylist')}</span>
                    </div>
                  )}
                  {info.is_playlist && !info.from_list && (
                    <div className="tf-note"><span className="amber">{t('tactical.feed.playlist')}</span> {t('tactical.feed.eachSaved')}</div>
                  )}
                </div>

                <div className="tf-acts">
                  <button type="button" className="tx-btn go tf-go" onClick={handleDownload}
                    disabled={(isDownloading && !scheduleLater) || submitting}>
                    {submitting ? t('tactical.feed.starting') : scheduleLater ? t('tactical.feed.at', { time: scheduleStart }) : isDownloading ? t('tactical.feed.active') : t('tactical.feed.download')}
                    <small>{isDownloading && playlistTotalCount > 1 ? (playlistCompletedCount + 1) + ' / ' + playlistTotalCount
                      : estimatedBytes ? '≈ ' + fmtBytes(estimatedBytes) : fmtLabel}</small>
                  </button>
                  <button type="button" className={'tx-btn' + (scheduleLater ? ' amber' : '')}
                    title={t('feed.actions.laterHint', { time: scheduleStart })} onClick={() => setScheduleLater(v => !v)}>
                    {t('tactical.feed.later')}{scheduleLater ? ' ✓' : ''}
                  </button>
                </div>
              </div>
            ) : !searchResults && (live || syncPlan || syncJobLabel ? (
              // Nothing analyzed and something runs (a sync, a retry, a download from the tray): it
              // takes the target's place, with the transfer column still beside it
              <ActiveTarget live={live} dlState={dlState} isPaused={isPaused} pipelineStage={pipelineStage}
                syncPlan={syncPlan} syncJobLabel={syncJobLabel} done={playlistCompletedCount} total={playlistTotalCount}
                failed={syncPlan ? (failedItems || []).filter(i => i.jobId === syncPlan.jobId).length : 0} />
            ) : (
              <div className="tx-block tf-empty">
                <div className="tf-empty-grid tx-bracketed" aria-hidden="true"><Brackets size={8} inset={-3} /><Reg size={13} /></div>
                <p><b>{t('tactical.feed.noTarget')}</b> {t('tactical.feed.noTargetText')}</p>
              </div>
            ))}

            {searchResults && (
              <SearchResults results={searchResults} info={info} onClear={clearSearch} onPick={pickSearchResult} onPickMany={pickMany} />
            )}
            {isDownloading && dlState && dlState.library_id && info && (
              <Hatch className="warn">{t('tactical.feed.standby')}</Hatch>
            )}

            {/* D — the roster: what's left, what's done */}
            {hasRoster && (
              <div className="tx-block tf-roster">
                <div className="tf-roster-head">
                  <Caption num="C" title={t('tactical.feed.roster')} jp="名簿" />
                  {url && <div className="tx-menu"><button type="button" onClick={refreshPlaylistItems} title={t('tactical.feed.reloadHint')}>{t('tactical.feed.reload')}</button></div>}
                  <div className="tx-tabs" role="tablist">
                    <button type="button" role="tab" aria-selected={feedQTab === 'pending'} className={feedQTab === 'pending' ? 'on' : ''}
                      onClick={() => setFeedQTab('pending')}>{t('tactical.feed.pending', { count: pending })}</button>
                    <button type="button" role="tab" aria-selected={feedQTab === 'completed'} className={feedQTab === 'completed' ? 'on' : ''}
                      onClick={() => setFeedQTab('completed')}>{t('tactical.feed.done', { count: done })}</button>
                  </div>
                  {feedQTab === 'completed' && done > 0 && onClearCompleted && (
                    <div className="tx-menu"><button type="button" onClick={onClearCompleted}>{t('tactical.feed.clear')}</button></div>
                  )}
                </div>
                {feedQTab === 'pending' ? (
                  pending > 0 ? (
                    <div>
                      <SyncBanner plan={syncPlan} label={syncJobLabel} />
                      <PendingList items={playlistItems} setItems={setPlaylistItems} jobId={playlistJobId}
                        showNotif={showNotif} maxHeight={340}
                        skipHint={syncPlan ? t('queue.list.skipHint') : null} />
                    </div>
                  ) : (syncPlan || syncJobLabel) ? <SyncBanner plan={syncPlan} label={syncJobLabel} />
                    : <div className="tf-roster-empty tx-micro"><Node kind="diamond" />{fetchingItems ? t('tactical.feed.readingList') : t('tactical.feed.nothingLeft')}</div>
                ) : done > 0 ? (
                  <div className="pl-queue-list" style={{ maxHeight: 340 }}>
                    {completedItems.slice(0, 40).map((item, i) => (
                      <div key={i} className="tf-done">
                        <span className="n">{String(i + 1).padStart(2, '0')}</span>
                        {item.thumbnail
                          ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.visibility = 'hidden'; }} />
                          : <span className="ph" />}
                        <div style={{ minWidth: 0 }}>
                          <div className="t">{item.title || t('common.unknown')}</div>
                          <div className="m"><b>{t('tactical.feed.doneTag')}</b> · {item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}</div>
                        </div>
                        <FileActions path={item.file_path} />
                      </div>
                    ))}
                  </div>
                ) : <div className="tf-roster-empty tx-micro"><Node kind="diamond" />{t('tactical.feed.nothingDone')}</div>}
              </div>
            )}
          </div>

          {/* The transfer instrument */}
          <Transfer live={live} dlState={dlState} isPaused={isPaused} trace={trace} pipelineStage={pipelineStage}
            info={info} playlistTotalCount={playlistTotalCount} playlistCompletedCount={playlistCompletedCount}
            onPause={onPause} onResume={onResume} handleCancel={handleCancel}
            diskFree={diskFree} estimatedBytes={estimatedBytes} wontFit={wontFit} />
        </div>
      </div>

      {vaultLinkPrompt && (
        <VaultLinkPromptModal info={info} url={url} config={config} opts={currentOpts()} onClose={closeVaultLinkPrompt}
          onJustDownload={promptJustDownload} onLinkAndDownload={promptLinkAndDownload} showNotif={showNotif} />
      )}
    </div>
  );
}

// What is downloading, where an analyzed target would be: the sync's name, the item, its progress
// and the sync's tally
function ActiveTarget({ live, dlState, isPaused, pipelineStage, syncPlan, syncJobLabel, done, total, failed }) {
  const sync = syncPlan ? syncPlan.name : syncJobLabel ? syncName(syncJobLabel) : '';
  const upToDate = !!syncPlan && syncPlan.new === 0;
  const pct = live ? Math.floor(dlState.pct || 0) : 0;
  const processing = live && (pipelineStage === 'processing' || pipelineStage === 'indexing');
  const itemTitle = live ? dlState.current_item_title || dlState.filename : '';
  const state = !live ? t('tactical.feed.queued') : isPaused ? t('tactical.feed.paused') : processing ? t('tactical.feed.processing') : itemTitle ? t('tactical.feed.receiving') : t('tactical.feed.reading');
  const title = itemTitle || (upToDate ? t('tactical.feed.upToDate')
    : live ? (sync ? t('tactical.feed.readingPlaylist') : t('tactical.feed.starting')) : t('tactical.feed.readLater'));
  const thumb = live ? dlState.current_item_thumb : null;
  const nth = String(Math.min(done + 1, total)).padStart(2, '0');

  return (
    <div className={'tx-block tf-active tx-bracketed' + (isPaused ? ' paused' : '')}>
      <Brackets />
      <Caption title={sync ? t('tactical.feed.sync') : t('tactical.feed.download')} jp={sync ? '同期' : '受信'}>
        <span className={'tf-active-state' + (live ? ' live' : '')}><i aria-hidden="true" />{state}</span>
      </Caption>
      <div className="tf-active-body">
        <div className="tf-thumb tx-bracketed">
          <Brackets size={9} inset={-5} />
          {thumb
            ? <img key={thumb} src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} />
            : <Reg size={17} />}
          {total > 1 && <LabelBlock className="dark sm" value={nth} caption={t('tactical.feed.of', { total })} />}
        </div>
        <div className="tf-active-info">
          {sync && <div className="tf-active-name" title={sync}>{sync}</div>}
          <div className="tf-active-title" title={title}>{title}</div>
          <div className="tf-active-bar">
            <SegBar value={pct / 100} segments={48} className="hot" />
            <b>{live ? fmtPct(pct) : '—'}</b>
          </div>
          {syncPlan && (
            <dl className="tf-facts">
              <div><dt>{t('tactical.feed.newDone')}</dt><dd>{done} / {syncPlan.new}</dd></div>
              <div><dt>{t('tactical.feed.inFolder')}</dt><dd>{syncPlan.have}</dd></div>
              <div><dt>{t('tactical.feed.inPlaylist')}</dt><dd>{syncPlan.total}</dd></div>
              <div><dt>{t('tactical.feed.failed')}</dt><dd className={failed ? 'err' : ''}>{failed}</dd></div>
            </dl>
          )}
        </div>
      </div>
      <ScanLine active={live && !isPaused} />
    </div>
  );
}

function Transfer({ live, dlState, isPaused, trace, pipelineStage, info, playlistTotalCount, playlistCompletedCount,
  onPause, onResume, handleCancel, diskFree, estimatedBytes, wontFit }) {
  const pct = live ? (dlState.pct || 0) : 0;
  const processing = live && (pipelineStage === 'processing' || pipelineStage === 'indexing');
  const state = !live ? t('tactical.feed.standingState') : isPaused ? t('tactical.feed.paused') : processing ? t('tactical.feed.processing') : t('tactical.feed.receiving');
  const multi = playlistTotalCount > 1;
  const item = String(Math.min(playlistCompletedCount + 1, playlistTotalCount)).padStart(2, '0');
  const stepAt = { starting: 0, processing: 3, indexing: 4, done: 5 }[pipelineStage] ?? 2;
  const [speedNum, speedUnit] = live ? fmtSpeed(dlState.speed).split(' ') : ['—', t('tactical.feed.speed')];
  const thumb = live && (dlState.current_item_thumb || (info && info.thumbnail));
  const share = estimatedBytes && diskFree ? Math.min(1, estimatedBytes / diskFree) : 0;
  const got = live && dlState.downloaded ? fmtBytes(dlState.downloaded).split(' ') : ['—'];

  return (
    <div className={'tx-block tf-xfer tx-bracketed' + (live ? ' live' : '') + (isPaused ? ' paused' : '')} data-tour="feed-progress">
      <Brackets />
      <Caption num="D" title={t('tactical.feed.transfer')} jp="転送" />
      <div className="tf-xfer-state">
        <b><i aria-hidden="true" />{state}</b>
        <span>{multi && live ? t('tactical.feed.item', { nth: item, total: String(playlistTotalCount).padStart(2, '0') }) : live ? t('tactical.feed.single') : t('tactical.feed.noJob')}</span>
      </div>

      <div className="tf-ringwrap">
        <RingGauge value={pct / 100} size={236} live={live && !isPaused} warn={isPaused}>
          {live ? (
            <>
              <div className="tf-pct" key={Math.floor(pct)}>{Math.floor(pct)}<small>{pctSign()}</small></div>
              <div className="tf-pct-cap">{isPaused ? t('tactical.feed.paused') : multi ? tp('tactical.feed.itemOf', { nth: <b key="nth">{item}</b>, total: String(playlistTotalCount).padStart(2, '0') }) : fmtAmount(dlState)}</div>
            </>
          ) : (
            <>
              <div className="tf-pct tf-pct-idle" aria-label={t('tactical.feed.idle')}>--</div>
              <div className="tf-pct-cap">{t('tactical.feed.standingBy')}</div>
            </>
          )}
        </RingGauge>
      </div>

      <div className="tf-readouts">
        <LabelBlock className="dark" value={speedNum} caption={speedUnit.toUpperCase()} />
        <LabelBlock className="dark" value={live ? fmtEta(dlState.eta) : '—'} caption={t('tactical.feed.eta')} />
        <LabelBlock className="dark" value={got[0]} caption={got[1] ? t('tactical.feed.doneUnit', { unit: got[1].toUpperCase() }) : t('tactical.feed.received')} />
      </div>

      <Spark samples={trace} className={live && !isPaused ? 'live' : ''} label={live ? t('tactical.feed.speedTrace') : t('tactical.feed.speedTraceIdle')} />

      {live && (
        <div className="tf-now">
          {thumb ? <img src={thumb} alt="" onError={e => { e.target.style.visibility = 'hidden'; }} /> : <span className="ph" />}
          <div style={{ minWidth: 0 }}>
            <div className="s">{t('tactical.feed.now')}{info && info.is_playlist ? ' · ' + (info.title || '').toUpperCase().slice(0, 28) : ''}</div>
            <div className="t">{dlState.current_item_title || (info && info.title) || dlState.filename || t('tactical.feed.downloading')}</div>
          </div>
          <ScanLine active={!isPaused} />
        </div>
      )}

      <div className="tf-steps" aria-label={t('tactical.feed.pipeline')}>
        {STEPS.map((s, i) => {
          const cls = !live ? '' : i < stepAt ? 'done' : i === stepAt ? 'now' : '';
          return <div key={s} className={'tf-step ' + cls}><Node kind="diamond" size={9} filled={cls === 'done'} />{t('tactical.feed.steps.' + s)}</div>;
        })}
      </div>

      <div className="tf-ctl">
        {isPaused
          ? <button type="button" className="tx-btn amber" onClick={onResume} disabled={!live}>{t('tactical.feed.resume')}</button>
          : <button type="button" className="tx-btn" onClick={onPause} disabled={!live}>{t('tactical.feed.pause')}</button>}
        <button type="button" className="tx-btn danger" onClick={handleCancel} disabled={!live}>{t('tactical.feed.cancel')}</button>
      </div>

      <div className="tf-disk" title={t('tactical.feed.diskHint')}>
        <div className="tf-disk-row">
          <span className="tx-micro">{t('tactical.feed.destDisk')}</span>
          <b className={wontFit ? 'err' : ''}>{diskFree ? t('tactical.feed.free', { size: fmtBytes(diskFree) }) : '—'}</b>
        </div>
        <div className="tf-disk-bar">
          <span className={'tf-disk-fill' + (wontFit ? ' err' : '')} style={{ transform: `scaleX(${estimatedBytes ? Math.max(share, 0.01) : 1})` }} />
        </div>
        <div className="tf-disk-scale">
          <span>0</span>
          <span>{estimatedBytes ? t(wontFit ? 'tactical.feed.wontFitSize' : 'tactical.feed.thisDownload', { size: fmtBytes(estimatedBytes) }) : t('tactical.feed.noEstimate')}</span>
        </div>
      </div>
    </div>
  );
}
