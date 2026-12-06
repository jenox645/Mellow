// Theme Tactical's Queue: the TRANSFER BOARD (gui/themes/tactical/DIRECTION.md). Running downloads are lanes,
// each with its own ring gauge, segment bar and readouts; waiting, failed and cancelled jobs are a manifest
// (order, schedule, start now, remove, retry); a playlist's items sit in the bay below. The logic is
// useQueuePage (pages/queue-logic.js); this view only draws it.
'use strict';

import { fmtBytes, fmtDuration, fmtEta, fmtSpeed, timeAgo } from '../../lib/util.js';
import { FileActions, SyncBanner } from '../../components/common.jsx';
import { PendingList } from '../../components/pending-list.jsx';
import { Brackets, Caption, Hatch, LabelBlock, Node, RingGauge, SegBar, Spark } from './ornaments.jsx';
import { PageHead, useSpeedTrace } from './feed.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');
const scheduled = job => job.status === 'queued' && job.not_before && job.not_before * 1000 > Date.now();
const clock = secs => new Date(secs * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

export function TacticalQueueView({
  dlState, showNotif, activeJobs, playlistItems, setPlaylistItems, completedItems, failedItems, playlistTotalCount,
  playlistCompletedCount, isPaused, pausedCount, failedCount, syncJobLabel, syncPlan, playlistJobId, onPause, onResume,
  onClearCompleted, onClearFailed, isDownloading, activeCount, queueCount, queuedJobsCount, jobs, handleCancelJob,
  startJobNow, retryJob, handleReorder, handleCancel, qTab, setQTab, handleRetryFailed, handleRetryAll,
}) {
  const running = jobs.filter(j => j.status === 'active');
  const waiting = jobs.filter(j => j.status !== 'active');
  const queued = jobs.filter(j => j.status === 'queued');
  const lanes = running.length ? running : (isDownloading && dlState ? [{ id: '_primary', label: dlState.current_item_title || 'Download' }] : []);
  // The speed trace of the download the App pins (the panel's job), drawn in its lane
  const trace = useSpeedTrace(dlState, !!(isDownloading && dlState) && !isPaused);
  const hasList = (playlistItems && playlistItems.length > 0) || (completedItems && completedItems.length > 0)
    || (failedItems && failedItems.length > 0) || syncPlan || syncJobLabel;

  return (
    <div className="content active tq-page">
      <PageHead num="02" kicker="SECTION 02 // LOGISTICS" title="TRANSFER BOARD" jp="転送">
        <div className="tq-stats" data-tour="queue-stats">
          <LabelBlock value={pad(activeCount)} caption="ACTIVE" className={activeCount ? 'live' : ''} />
          <LabelBlock value={pad(queued.length + queueCount)} caption="QUEUED" />
          <LabelBlock value={pad(isPaused ? activeCount : (pausedCount || 0))} caption="PAUSED" className={isPaused ? 'warn' : ''} />
          <LabelBlock value={pad(failedCount || 0)} caption="FAILED" className={failedCount ? 'bad' : ''} />
          {playlistItems && playlistItems.length > 0 && (
            <button type="button" className="tx-btn danger" onClick={() => setPlaylistItems && setPlaylistItems(null)}>Clear list</button>
          )}
        </div>
      </PageHead>

      <section className="tx-block tq-lanes" data-tour="queue-active">
        <Caption num="A" title="LANES" jp="稼働">{lanes.length ? <span className="tq-cap-note">{lanes.length} RUNNING{isPaused ? ' · HOLD' : ''}</span> : null}</Caption>
        {lanes.length === 0 && (
          <div className="tq-idle"><Node kind="dot" size={10} /> <span>ALL LANES IDLE</span><span className="tq-idle-sub">Paste a link in INTAKE to start a transfer.</span></div>
        )}
        {lanes.map((job, i) => {
          const primary = job.id === '_primary' || (dlState && dlState.job_id === job.id) || lanes.length === 1;
          const live = (activeJobs && activeJobs[job.id]) || (primary && dlState) || {};
          const pct = Number(live.pct) || 0;
          const title = live.title || live.current_item_title || job.label || job.url;
          const thumb = live.thumb || live.current_item_thumb;
          return (
            <div key={job.id} className={'tq-lane tx-bracketed' + (isPaused ? ' paused' : '')} style={{ animationDelay: i * 50 + 'ms' }}>
              <Brackets size={9} inset={-3} />
              <RingGauge value={pct / 100} size={128} live={!isPaused} warn={isPaused}>
                <span className="tq-ring-val">{isPaused ? 'HOLD' : Math.round(pct)}<small>{isPaused ? '' : '%'}</small></span>
              </RingGauge>
              <div className="tq-lane-body">
                <div className="tq-lane-top"><span className="tq-lane-id">LANE {pad(i + 1)}</span><span className="tq-lane-type">{(job.type || 'feed').toUpperCase()}</span>
                  {primary && playlistTotalCount > 1 && <span className="tq-lane-type">ITEM {playlistCompletedCount + 1}/{playlistTotalCount}</span>}</div>
                <div className="tq-lane-title" title={title}>{title}</div>
                <SegBar value={pct / 100} segments={40} />
                <div className="tq-lane-reads">
                  <span><i>SPD</i>{fmtSpeed(live.speed)}</span>
                  <span><i>ETA</i>{fmtEta(live.eta)}</span>
                  {primary && dlState && dlState.total ? <span><i>RCV</i>{fmtBytes(dlState.downloaded)} / {fmtBytes(dlState.total)}</span> : null}
                  {primary && trace.length > 1 && <Spark samples={trace} width={300} height={26} className="live tq-lane-trace" label="SPEED" />}
                </div>
              </div>
              {thumb ? <img className="tq-lane-thumb" src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="tq-lane-thumb ph" aria-hidden="true" />}
              <div className="tq-lane-keys">
                {primary && (isPaused ? <button type="button" className="tx-btn on" onClick={onResume}>▶ Resume</button>
                  : <button type="button" className="tx-btn" onClick={onPause}>❚❚ Pause</button>)}
                <button type="button" className="tx-btn danger" onClick={() => (job.id === '_primary' ? handleCancel() : handleCancelJob(job))}>Cancel</button>
              </div>
            </div>
          );
        })}
      </section>

      {waiting.length > 0 && (
        <section className="tx-block tq-manifest" data-tour="queue-jobs">
          <Caption num="B" title="MANIFEST" jp="待機"><span className="tq-cap-note">{queued.length} QUEUED</span></Caption>
          <table className="tq-table">
            <thead><tr><th>#</th><th>TYPE</th><th>JOB</th><th>STATUS</th><th>ORDER</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {waiting.map((job, i) => (
                <tr key={job.id} className={job.status}>
                  <td className="num">{pad(i + 1)}</td>
                  <td className="mono">{(job.type || 'feed').toUpperCase()}</td>
                  <td className="job" title={job.label || job.url}>{job.label || job.url}{job.error && <em title={job.error}>{job.error}</em>}</td>
                  <td>
                    {scheduled(job) ? (
                      <span className="tq-sched" title={'Starts ' + new Date(job.not_before * 1000).toLocaleString()}>
                        <Node kind="diamond" size={7} /> T-{clock(job.not_before)}
                        <button type="button" className="tx-btn go sm" onClick={() => startJobNow(job)}>Start now</button>
                      </span>
                    ) : job.status === 'failed' ? <Hatch>FAILED</Hatch> : <span className={'tq-status ' + job.status}>{(job.status || '').toUpperCase()}</span>}
                  </td>
                  <td className="tq-order">
                    {job.status === 'queued' && queuedJobsCount > 1 && (<>
                      <button type="button" title="Run earlier" disabled={(job.queue_position || 0) === 0} onClick={() => handleReorder(job, -1)}>▲</button>
                      <button type="button" title="Run later" disabled={(job.queue_position || 0) >= queuedJobsCount - 1} onClick={() => handleReorder(job, 1)}>▼</button>
                    </>)}
                  </td>
                  <td className="acts">
                    {job.status === 'queued' && <button type="button" className="tx-btn sm" title="Remove from queue" onClick={() => handleCancelJob(job)}>✕</button>}
                    {(job.status === 'failed' || job.status === 'cancelled') && <button type="button" className="tx-btn sm" title="Run this job again, with the same options" onClick={() => retryJob(job)}>↻ Retry</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="tx-block tq-bay" data-tour="queue-playlist">
        <Caption num="C" title="BAY" jp="一覧">
          {hasList && (
            <span className="tx-menu tq-tabs">
              <button type="button" className={qTab === 'pending' ? 'on' : ''} onClick={() => setQTab('pending')}>Pending {playlistItems ? playlistItems.length : 0}</button>
              <button type="button" className={qTab === 'completed' ? 'on' : ''} onClick={() => setQTab('completed')}>Completed {completedItems ? completedItems.length : 0}</button>
              {syncPlan && syncPlan.have > 0 && <button type="button" data-tour="queue-in-folder" className={qTab === 'have' ? 'on' : ''}
                title="Items of the playlist the folder already has: the sync skips them" onClick={() => setQTab('have')}>In folder {syncPlan.have}</button>}
              <button type="button" className={(qTab === 'failed' ? 'on' : '') + (failedItems && failedItems.length ? ' bad' : '')} onClick={() => setQTab('failed')}>Failed {failedItems ? failedItems.length : 0}</button>
            </span>
          )}
          {qTab === 'completed' && completedItems && completedItems.length > 0 && onClearCompleted && <button type="button" className="tx-btn sm danger" onClick={onClearCompleted}>Clear</button>}
          {qTab === 'failed' && failedItems && failedItems.filter(i => i.url).length > 1 && <button type="button" className="tx-btn sm" onClick={handleRetryAll}>↻ Retry all</button>}
          {qTab === 'failed' && failedItems && failedItems.length > 0 && onClearFailed && <button type="button" className="tx-btn sm danger" onClick={onClearFailed}>Clear</button>}
        </Caption>
        {!hasList ? <div className="tq-idle"><Node kind="diamond" size={8} /> <span>BAY EMPTY</span><span className="tq-idle-sub">A playlist's items appear here while it downloads.</span></div> : (
          <>
            <SyncBanner plan={syncPlan} label={syncJobLabel} />
            {qTab === 'have' && syncPlan ? (
              <ol className="tq-list">
                {syncPlan.haveItems.map(item => (
                  <li key={item.idx + ':' + item.id}><span className="num">{pad(item.idx)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="ph" aria-hidden="true" />}
                    <span className="t">{item.title || 'Unknown'}</span><span className="m">IN FOLDER{item.duration ? ' · ' + fmtDuration(item.duration) : ''}</span></li>
                ))}
                {syncPlan.have > syncPlan.haveItems.length && <li className="tq-more">+{syncPlan.have - syncPlan.haveItems.length} MORE ALREADY IN THE FOLDER</li>}
              </ol>
            ) : qTab === 'failed' ? (
              <ol className="tq-list">
                {(failedItems || []).map((item, i) => (
                  <li key={i}><span className="num">{pad(i + 1)}</span><Hatch>{(item.reason || 'error').replace('_', ' ').toUpperCase()}</Hatch>
                    <span className="t" title={item.title}>{item.hint || item.title}</span>
                    <span className="m">{timeAgo(item.failedAt)}{item.url && <button type="button" className="tx-btn sm" onClick={() => handleRetryFailed(item)}>↻ Retry</button>}</span></li>
                ))}
                {(!failedItems || failedItems.length === 0) && <li className="tq-more">NO FAILURES — ALL CLEAR</li>}
              </ol>
            ) : qTab === 'pending' ? (
              syncPlan && (!playlistItems || playlistItems.length === 0)
                ? <div className="tq-more">{syncPlan.new > 0 ? 'FINISHING UP…' : 'NOTHING NEW — THE FOLDER HAS EVERY ITEM'}</div>
                : <PendingList items={playlistItems || []} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif}
                  skipHint={syncPlan ? '✕ SKIPS THIS TIME (THE NEXT SYNC TRIES AGAIN)' : null} />
            ) : (
              <ol className="tq-list">
                {(completedItems || []).map((item, i) => (
                  <li key={i}><span className="num">{pad(i + 1)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="ph" aria-hidden="true" />}
                    <span className="t">{item.title || 'Unknown'}</span>
                    <span className="m">{item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}<FileActions path={item.file_path} /></span></li>
                ))}
                {(!completedItems || completedItems.length === 0) && <li className="tq-more">NO COMPLETED ITEMS YET</li>}
              </ol>
            )}
          </>
        )}
      </section>
    </div>
  );
}
