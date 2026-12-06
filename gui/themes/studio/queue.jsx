// Theme Studio's Queue (gui/themes/studio/DIRECTION.md): a running order. What runs sits on timelines with a
// playhead and a level meter; what waits is a numbered order (reorder, start now, remove, retry); a playlist's
// items are listed below. The logic is useQueuePage (pages/queue-logic.js).
'use strict';

import { fmtBytes, fmtDuration, fmtEta, fmtSpeed, timeAgo } from '../../lib/util.js';
import { FileActions, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { LevelMeter, Readout, SectionHead, Timeline } from './ornaments.jsx';

const scheduled = job => job.status === 'queued' && job.not_before && job.not_before * 1000 > Date.now();
const clock = secs => new Date(secs * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

export function StudioQueueView({
  dlState, showNotif, activeJobs, playlistItems, setPlaylistItems, completedItems, failedItems, playlistTotalCount,
  playlistCompletedCount, isPaused, pausedCount, failedCount, syncJobLabel, syncPlan, playlistJobId, onPause, onResume,
  onClearCompleted, onClearFailed, isDownloading, activeCount, queueCount, queuedJobsCount, jobs, handleCancelJob,
  startJobNow, retryJob, handleReorder, handleCancel, qTab, setQTab, handleRetryFailed, handleRetryAll,
}) {
  const running = jobs.filter(j => j.status === 'active');
  const waiting = jobs.filter(j => j.status !== 'active');
  const queued = jobs.filter(j => j.status === 'queued');
  const rows = running.length ? running : (isDownloading && dlState ? [{ id: '_primary', label: dlState.current_item_title || 'Download' }] : []);
  const peak = Math.max(1, ...Object.values(activeJobs || {}).map(j => j.speed || 0), (dlState && dlState.speed) || 0);
  const hasList = (playlistItems && playlistItems.length > 0) || (completedItems && completedItems.length > 0)
    || (failedItems && failedItems.length > 0) || syncPlan || syncJobLabel;

  return (
    <div className="content active st-page st-queue">
      <div className="st-lib-figs" data-tour="queue-stats">
        <Readout value={activeCount} label="RUNNING" />
        <Readout value={queued.length + queueCount} label="WAITING" />
        <Readout value={isPaused ? activeCount : (pausedCount || 0)} label="PAUSED" />
        <Readout value={failedCount || 0} label="FAILED" className={failedCount ? 'bad' : ''} />
        {playlistItems && playlistItems.length > 0 && (
          <button type="button" className="st-text-btn danger st-push" onClick={() => setPlaylistItems && setPlaylistItems(null)}>Clear the list</button>
        )}
      </div>

      <section className="st-q-sec" data-tour="queue-active">
        <SectionHead n="1" title="Running" aside={rows.length ? rows.length + (isPaused ? ' · paused' : '') : 'nothing'} />
        {rows.length === 0 && <p className="st-note">Nothing runs. Paste a link in the Feed to start.</p>}
        {rows.map((job, i) => {
          const primary = job.id === '_primary' || (dlState && dlState.job_id === job.id) || rows.length === 1;
          const live = (activeJobs && activeJobs[job.id]) || (primary && dlState) || {};
          const pct = Number(live.pct) || 0;
          const title = live.title || live.current_item_title || job.label || job.url;
          return (
            <div key={job.id} className={'st-run' + (isPaused ? ' paused' : '')} style={{ animationDelay: i * 40 + 'ms' }}>
              <div className="st-run-pct">{isPaused ? '❚❚' : Math.round(pct)}<small>{isPaused ? '' : '%'}</small></div>
              <div className="st-run-body">
                <div className="st-kicker"><span>{(job.type || 'feed')}{job.label && title !== job.label ? ' · ' + job.label : ''}</span>
                  {primary && playlistTotalCount > 1 && <span>item {playlistCompletedCount + 1} of {playlistTotalCount}</span>}</div>
                <div className="st-run-title" title={title}>{title}</div>
                <Timeline value={pct / 100} />
              </div>
              <div className="st-run-side">
                <LevelMeter value={(live.speed || 0) / peak} bars={10} />
                <Readout value={fmtSpeed(live.speed)} label="" />
                <Readout value={fmtEta(live.eta)} label="ETA" />
                {primary && dlState && dlState.total ? <span className="st-run-bytes">{fmtBytes(dlState.downloaded)} of {fmtBytes(dlState.total)}</span> : null}
                <span className="st-run-keys">
                  {primary && (isPaused ? <button type="button" className="st-btn" onClick={onResume}>▶ Resume</button>
                    : <button type="button" className="st-btn" onClick={onPause}>❚❚ Pause</button>)}
                  <button type="button" className="st-btn danger" onClick={() => (job.id === '_primary' ? handleCancel() : handleCancelJob(job))}>Cancel</button>
                </span>
              </div>
            </div>
          );
        })}
      </section>

      {waiting.length > 0 && (
        <section className="st-q-sec" data-tour="queue-jobs">
          <SectionHead n="2" title="Running order" aside={queued.length + ' waiting'} />
          <ol className="st-list st-order">
            {waiting.map((job, i) => (
              <li key={job.id} className={job.status}>
                <span className="st-list-n">{i + 1}</span>
                <span className="st-order-type">{job.type || 'feed'}</span>
                <span className="st-list-t" title={job.label || job.url}>{job.label || job.url}</span>
                <span className="st-order-st">
                  {job.error && <em className="bad" title={job.error}>{job.error}</em>}
                  {scheduled(job) ? (<>
                    <span title={'Starts ' + new Date(job.not_before * 1000).toLocaleString()}>⏾ {clock(job.not_before)}</span>
                    <button type="button" className="st-text-btn" onClick={() => startJobNow(job)}>Start now</button>
                  </>) : <span className={job.status}>{job.status}</span>}
                  {job.status === 'queued' && queuedJobsCount > 1 && (
                    <span className="st-order-move">
                      <button type="button" title="Run earlier" disabled={(job.queue_position || 0) === 0} onClick={() => handleReorder(job, -1)}>↑</button>
                      <button type="button" title="Run later" disabled={(job.queue_position || 0) >= queuedJobsCount - 1} onClick={() => handleReorder(job, 1)}>↓</button>
                    </span>
                  )}
                  {job.status === 'queued' && <button type="button" className="st-icon-btn" title="Remove from queue" onClick={() => handleCancelJob(job)}>×</button>}
                  {(job.status === 'failed' || job.status === 'cancelled') && <button type="button" className="st-text-btn" title="Run this job again, with the same options" onClick={() => retryJob(job)}>Retry</button>}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}

      <section className="st-q-sec" data-tour="queue-playlist">
        <SectionHead n={waiting.length ? '3' : '2'} title="The list" aside={hasList ? (
          <span className="st-tabs">
            <button type="button" className={'st-tab' + (qTab === 'pending' ? ' on' : '')} onClick={() => setQTab('pending')}>Waiting {playlistItems ? playlistItems.length : 0}</button>
            <button type="button" className={'st-tab' + (qTab === 'completed' ? ' on' : '')} onClick={() => setQTab('completed')}>Done {completedItems ? completedItems.length : 0}</button>
            {syncPlan && syncPlan.have > 0 && (
              <button type="button" className={'st-tab' + (qTab === 'have' ? ' on' : '')} data-tour="queue-in-folder" title="Items of the playlist the folder already has: the sync skips them" onClick={() => setQTab('have')}>In the folder {syncPlan.have}</button>
            )}
            <button type="button" className={'st-tab' + (qTab === 'failed' ? ' on' : '') + (failedItems && failedItems.length ? ' bad' : '')} onClick={() => setQTab('failed')}>Failed {failedItems ? failedItems.length : 0}</button>
            {qTab === 'completed' && completedItems && completedItems.length > 0 && onClearCompleted && <button type="button" className="st-text-btn danger" onClick={onClearCompleted}>Clear</button>}
            {qTab === 'failed' && failedItems && failedItems.filter(i => i.url).length > 1 && <button type="button" className="st-text-btn" onClick={handleRetryAll}>Retry all</button>}
            {qTab === 'failed' && failedItems && failedItems.length > 0 && onClearFailed && <button type="button" className="st-text-btn danger" onClick={onClearFailed}>Clear</button>}
          </span>) : 'empty'} />
        {!hasList ? <p className="st-note">No playlist in the queue. Paste one in the Feed.</p> : (
          <>
            <SyncBanner plan={syncPlan} label={syncJobLabel} />
            {qTab === 'have' && syncPlan ? (
              <ol className="st-list">
                {syncPlan.haveItems.map(item => (
                  <li key={item.idx + ':' + item.id}>
                    <span />
                    <span className="st-list-n">{item.idx}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="st-pic-none small" aria-hidden="true">✓</span>}
                    <span className="st-list-t">{item.title || 'Unknown'}</span>
                    <span className="st-list-m">in the folder{item.duration ? ' · ' + fmtDuration(item.duration) : ''}</span>
                  </li>
                ))}
                {syncPlan.have > syncPlan.haveItems.length && <li className="st-note">+{syncPlan.have - syncPlan.haveItems.length} more already in the folder</li>}
              </ol>
            ) : qTab === 'failed' ? (
              <ol className="st-list">
                {(failedItems || []).map((item, i) => (
                  <li key={i}>
                    <span />
                    <span className={'st-fail ' + (item.reason === 'geo_blocked' ? 'geo' : '')}>{(item.reason || 'error').replace('_', ' ')}</span>
                    <span />
                    <span className="st-list-t" title={item.title}>{item.hint || item.title}</span>
                    <span className="st-list-m">{timeAgo(item.failedAt)} {item.url && <button type="button" className="st-text-btn" onClick={() => handleRetryFailed(item)}>Retry</button>}</span>
                  </li>
                ))}
                {(!failedItems || failedItems.length === 0) && <li className="st-note">No failures.</li>}
              </ol>
            ) : qTab === 'pending' ? (
              syncPlan && (!playlistItems || playlistItems.length === 0)
                ? <p className="st-note">{syncPlan.new > 0 ? 'Finishing up…' : 'Nothing new: the folder has every item.'}</p>
                : <PendingList items={playlistItems || []} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif}
                  skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} />
            ) : (
              <ol className="st-list">
                {(completedItems || []).map((item, i) => (
                  <li key={i}>
                    <span />
                    <span className="st-list-n">{i + 1}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="st-pic-none small" aria-hidden="true">✓</span>}
                    <span className="st-list-t">{item.title || 'Unknown'}</span>
                    <span className="st-list-m">{item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)} <FileActions path={item.file_path} /></span>
                  </li>
                ))}
                {(!completedItems || completedItems.length === 0) && <li className="st-note">Nothing finished yet.</li>}
              </ol>
            )}
          </>
        )}
      </section>
    </div>
  );
}
