// Theme Archive's Queue: FORMATION 編成 (gui/themes/archive/DIRECTION.md). The running downloads stand in
// tall slots side by side, each with its own halo; the next job waits in a dashed slot; the waiting jobs are
// a numbered roster and a playlist's items are listed below. The logic is useQueuePage (pages/queue-logic.js).
'use strict';

import { fmtBytes, fmtDuration, fmtEta, fmtSpeed, timeAgo } from '../../lib/util.js';
import { FileActions, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { Chevrons, Halo, HudRing, LabelBlock, Marker, Reticle, Slant, TickStrip } from './ornaments.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');
const scheduled = job => job.status === 'queued' && job.not_before && job.not_before * 1000 > Date.now();
const clock = secs => new Date(secs * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

export function ArchiveQueueView({
  dlState, showNotif, activeJobs, playlistItems, setPlaylistItems, completedItems, failedItems, playlistTotalCount,
  playlistCompletedCount, isPaused, pausedCount, failedCount, syncJobLabel, syncPlan, playlistJobId, onPause, onResume,
  onClearCompleted, onClearFailed, isDownloading, activeCount, queueCount, queuedJobsCount, jobs, handleCancelJob,
  startJobNow, retryJob, handleReorder, handleCancel, qTab, setQTab, handleRetryFailed, handleRetryAll,
}) {
  const running = jobs.filter(j => j.status === 'active');
  const waiting = jobs.filter(j => j.status !== 'active');
  const queued = jobs.filter(j => j.status === 'queued');
  const next = queued[0];
  const hasList = (playlistItems && playlistItems.length > 0) || (completedItems && completedItems.length > 0)
    || (failedItems && failedItems.length > 0) || syncPlan || syncJobLabel;
  // The download the main panel follows has no job row while it starts: give it a slot of its own
  const slots = running.length ? running : (isDownloading && dlState ? [{ id: '_primary', label: dlState.current_item_title || 'Download' }] : []);

  return (
    <div className="content active ar-page ar-queue">
      <div className="ar-queue-top">
        <div className="ar-figures" data-tour="queue-stats">
          <div><HudRing size={52} value={activeCount ? 1 : 0} spin={activeCount > 0 && !isPaused} /><span className="ar-micro">ACTIVE</span><b>{activeCount}</b></div>
          <div title="Downloads waiting to start, plus the items left in the running playlist">
            <HudRing size={52} tone="ink" value={Math.min(1, (queued.length + queueCount) / 20)} /><span className="ar-micro">QUEUED</span><b>{queued.length + queueCount}</b>
          </div>
          <div><HudRing size={52} tone="warn" value={isPaused || pausedCount ? 1 : 0} /><span className="ar-micro">PAUSED</span><b className={isPaused || pausedCount ? 'warn' : ''}>{isPaused ? activeCount : (pausedCount || 0)}</b></div>
          <div><HudRing size={52} tone="danger" value={failedCount ? 1 : 0} /><span className="ar-micro">FAILED</span><b className={failedCount ? 'bad' : ''}>{failedCount || 0}</b></div>
        </div>
        {playlistItems && playlistItems.length > 0 && (
          <Slant as="button" type="button" className="danger" onClick={() => setPlaylistItems && setPlaylistItems(null)}>CLEAR QUEUE</Slant>
        )}
      </div>

      {/* 01 SLOTS: what runs now */}
      <section className="ar-sec ar-q-slots" data-tour="queue-active">
        <div className="ar-sec-head">
          <LabelBlock n="01" label="SLOTS" jp="編成" />
          <span className="ar-micro">{slots.length ? slots.length + ' RUNNING' : 'NOTHING RUNNING'}{isPaused ? ' · ALL PAUSED' : ''}</span>
        </div>
        <div className="ar-slots">
          {slots.map((job, i) => {
            const primary = job.id === '_primary' || (dlState && dlState.job_id === job.id) || slots.length === 1;
            const live = (activeJobs && activeJobs[job.id]) || (primary && dlState) || {};
            const pct = Number(live.pct) || 0;
            const title = live.title || live.current_item_title || job.label || job.url;
            const thumb = live.thumb || live.current_item_thumb;
            return (
              <article key={job.id} className={'ar-slot-card' + (isPaused ? ' paused' : '')} style={{ animationDelay: i * 60 + 'ms' }}>
                <span className="ar-slot-num">{pad(i + 1)}</span>
                <span className="ar-hud-c tl" aria-hidden="true" /><span className="ar-hud-c br" aria-hidden="true" />
                <Marker kind="diamond" tone={isPaused ? 'warn' : 'accent'} className={isPaused ? '' : 'live'}>{isPaused ? 'on hold' : 'receiving'}</Marker>
                <Halo size={150} value={pct / 100} spin={!isPaused} main={isPaused ? 'PAUSE' : Math.round(pct) + '%'}
                  sub={isPaused ? 'ON HOLD' : fmtSpeed(live.speed)} />
                {thumb ? <img className="ar-slot-thumb" src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} /> : null}
                <div className="ar-slot-label ar-micro">{(job.type || 'feed').toUpperCase()}{job.label && title !== job.label ? ' · ' + job.label : ''}</div>
                <div className="ar-slot-name" title={title}>{title}</div>
                {primary && playlistTotalCount > 1 && (
                  <div className="ar-micro">ITEM {playlistCompletedCount + 1} OF {playlistTotalCount}</div>
                )}
                <div className="ar-slot-figs">
                  <span>ETA <b>{fmtEta(live.eta)}</b></span>
                  {primary && dlState && dlState.total ? <span><b>{fmtBytes(dlState.downloaded)}</b> / {fmtBytes(dlState.total)}</span> : null}
                </div>
                <TickStrip count={24} lit={Math.round((pct / 100) * 24)} />
                <div className="ar-slot-keys">
                  {primary && (isPaused
                    ? <Slant as="button" type="button" on onClick={onResume} title="Resume">▶ RESUME</Slant>
                    : <Slant as="button" type="button" onClick={onPause} title="Pause every download">⏸ PAUSE</Slant>)}
                  <Slant as="button" type="button" className="danger" title="Cancel this job"
                    onClick={() => (job.id === '_primary' ? handleCancel() : handleCancelJob(job))}>✕ CANCEL</Slant>
                </div>
              </article>
            );
          })}
          <article className="ar-slot-card next">
            <span className="ar-slot-num">{pad(slots.length + 1)}</span>
            {next ? (
              <>
                <div className="ar-micro">NEXT UP</div>
                <div className="ar-slot-name" title={next.label || next.url}>{next.label || next.url}</div>
                {scheduled(next) ? (
                  <>
                    <div className="ar-micro" title={'Starts ' + new Date(next.not_before * 1000).toLocaleString()}>⏾ STARTS AT {clock(next.not_before)}</div>
                    <Slant as="button" type="button" onClick={() => startJobNow(next)}>▶ START NOW</Slant>
                  </>
                ) : <div className="ar-micro"><Chevrons running /> WAITING FOR A FREE SLOT</div>}
              </>
            ) : (
              <>
                {!slots.length && <Reticle size={96} className="ar-slot-art" />}
                <div className="ar-micro">EMPTY SLOT</div>
                <div className="ar-slot-hint">{slots.length ? 'Nothing waits behind it.' : 'Paste a link in the Feed to start downloading.'}</div>
              </>
            )}
          </article>
        </div>
      </section>

      {/* 02 ROSTER: the jobs that wait, failed or were cancelled */}
      {waiting.length > 0 && (
        <section className="ar-sec ar-q-roster" data-tour="queue-jobs">
          <div className="ar-sec-head">
            <LabelBlock n="02" label="ROSTER" jp="待機" />
            <span className="ar-micro">{queued.length} QUEUED · {running.length} ACTIVE</span>
          </div>
          <ol className="ar-roster-list">
            {waiting.map((job, i) => (
              <li key={job.id} className={'ar-roster-row ' + job.status}>
                <span className="ar-roster-no">{pad(i + 1)}</span>
                <span className="ar-roster-type">{(job.type || 'feed').toUpperCase()}</span>
                <span className="ar-roster-name" title={job.label || job.url}>{job.label || job.url}</span>
                {job.error && <span className="ar-roster-err" title={job.error}>{job.error}</span>}
                {scheduled(job) ? (
                  <>
                    <span className="ar-roster-st" title={'Starts ' + new Date(job.not_before * 1000).toLocaleString()}>⏾ {clock(job.not_before)}</span>
                    <Slant as="button" type="button" onClick={() => startJobNow(job)}>▶ START NOW</Slant>
                  </>
                ) : <span className={'ar-roster-st ' + job.status}>{(job.status || '').toUpperCase()}</span>}
                {job.status === 'queued' && queuedJobsCount > 1 && (
                  <span className="ar-roster-move">
                    <button type="button" title="Run earlier" disabled={(job.queue_position || 0) === 0} onClick={() => handleReorder(job, -1)}>▲</button>
                    <button type="button" title="Run later" disabled={(job.queue_position || 0) >= queuedJobsCount - 1} onClick={() => handleReorder(job, 1)}>▼</button>
                  </span>
                )}
                {job.status === 'queued' && (
                  <button type="button" className="ar-roster-x" title="Remove from queue" onClick={() => handleCancelJob(job)}>✕</button>
                )}
                {(job.status === 'failed' || job.status === 'cancelled') && (
                  <Slant as="button" type="button" title="Run this job again, with the same options" onClick={() => retryJob(job)}>↻ RETRY</Slant>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* 03 THE LIST: a playlist's or a sync's items */}
      <section className="ar-sec ar-q-list" data-tour="queue-playlist">
        <div className="ar-sec-head">
          <LabelBlock n="03" label="THE LIST" />
          {hasList && (
            <div className="ar-roster-tabs" role="tablist">
              <QTab id="pending" qTab={qTab} setQTab={setQTab} n={playlistItems ? playlistItems.length : 0}>PENDING</QTab>
              <QTab id="completed" qTab={qTab} setQTab={setQTab} n={completedItems ? completedItems.length : 0}>COMPLETED</QTab>
              {syncPlan && syncPlan.have > 0 && (
                <QTab id="have" qTab={qTab} setQTab={setQTab} n={syncPlan.have} tour="queue-in-folder"
                  title="Items of the playlist the folder already has: the sync skips them">IN FOLDER</QTab>
              )}
              <QTab id="failed" qTab={qTab} setQTab={setQTab} n={failedItems ? failedItems.length : 0} bad>FAILED</QTab>
            </div>
          )}
          {qTab === 'completed' && completedItems && completedItems.length > 0 && onClearCompleted && (
            <button type="button" className="ar-link-btn danger" onClick={onClearCompleted}>CLEAR ✕</button>
          )}
          {qTab === 'failed' && failedItems && failedItems.filter(i => i.url).length > 1 && (
            <button type="button" className="ar-link-btn" title="Download every failed item again, with the options of the job it failed in"
              onClick={handleRetryAll}>↻ RETRY ALL</button>
          )}
          {qTab === 'failed' && failedItems && failedItems.length > 0 && onClearFailed && (
            <button type="button" className="ar-link-btn danger" onClick={onClearFailed}>CLEAR ✕</button>
          )}
        </div>
        {!hasList ? (
          <div className="ar-empty-line">NO PLAYLIST IN FORMATION · PASTE ONE IN THE FEED</div>
        ) : (
          <div className="ar-roster-body">
            <SyncBanner plan={syncPlan} label={syncJobLabel} />
            {qTab === 'have' && syncPlan ? (
              <ol className="ar-done-list">
                {syncPlan.haveItems.map(item => (
                  <li key={item.idx + ':' + item.id} className="ar-done">
                    <span className="ar-done-no">{pad(item.idx)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />
                      : <span className="ar-thumb-ph small" aria-hidden="true">✓</span>}
                    <div className="ar-done-text">
                      <div className="ar-done-title">{item.title || 'Unknown'}</div>
                      <div className="ar-micro">IN FOLDER{item.uploader ? ' · ' + item.uploader : ''}{item.duration ? ' · ' + fmtDuration(item.duration) : ''}</div>
                    </div>
                  </li>
                ))}
                {syncPlan.have > syncPlan.haveItems.length && (
                  <li className="ar-empty-line">+{syncPlan.have - syncPlan.haveItems.length} MORE ALREADY IN THE FOLDER</li>
                )}
              </ol>
            ) : qTab === 'failed' ? (
              <ol className="ar-done-list">
                {(failedItems || []).map((item, i) => (
                  <li key={i} className="ar-fail">
                    <span className={'ar-fail-why' + (item.reason === 'geo_blocked' ? ' geo' : '')}>{(item.reason || 'error').toUpperCase()}</span>
                    <div className="ar-done-text" title={item.title}>
                      {item.hint && <div className="ar-done-title">{item.hint}</div>}
                      <div className="ar-micro">{item.title}</div>
                    </div>
                    <span className="ar-micro">{timeAgo(item.failedAt)}</span>
                    {item.url && <Slant as="button" type="button" onClick={() => handleRetryFailed(item)}>↻ RETRY</Slant>}
                  </li>
                ))}
                {(!failedItems || failedItems.length === 0) && <li className="ar-empty-line">NO FAILURES — ALL CLEAR</li>}
              </ol>
            ) : qTab === 'pending' ? (
              syncPlan && (!playlistItems || playlistItems.length === 0) ? (
                <div className="ar-empty-line">{syncPlan.new > 0 ? 'FINISHING UP…' : 'NOTHING NEW — THE FOLDER HAS EVERY ITEM'}</div>
              ) : (
                <PendingList items={playlistItems || []} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif}
                  skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} />
              )
            ) : (
              <ol className="ar-done-list">
                {(completedItems || []).map((item, i) => (
                  <li key={i} className="ar-done">
                    <span className="ar-done-no">{pad(i + 1)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} />
                      : <span className="ar-thumb-ph small" aria-hidden="true">✓</span>}
                    <div className="ar-done-text">
                      <div className="ar-done-title">{item.title || 'Unknown'}</div>
                      <div className="ar-micro">DONE · {item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}</div>
                    </div>
                    <FileActions path={item.file_path} />
                  </li>
                ))}
                {(!completedItems || completedItems.length === 0) && <li className="ar-empty-line">NO COMPLETED ITEMS YET</li>}
              </ol>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function QTab({ id, qTab, setQTab, n, bad, tour, title, children }) {
  return (
    <button type="button" role="tab" aria-selected={qTab === id} data-tour={tour} title={title}
      className={'ar-rtab' + (qTab === id ? ' on' : '') + (bad && n ? ' bad' : '')} onClick={() => setQTab(id)}>
      <span className="ar-key-in">{children} <b>{n}</b></span>
    </button>
  );
}
