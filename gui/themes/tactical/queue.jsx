// Theme Tactical's Queue: the TRANSFER BOARD (gui/themes/tactical/DIRECTION.md). Running downloads are lanes,
// each with its own ring gauge, segment bar and readouts; waiting, failed and cancelled jobs are a manifest
// (order, schedule, start now, remove, retry); a playlist's items sit in the bay below. The logic is
// useQueuePage (pages/queue-logic.js); this view only draws it.
'use strict';

import { dateLocale, t } from '../../lib/i18n.js';
import { fmtBytes, fmtDuration, fmtEta, fmtSpeed, jobName, jobTypeName, pctSign, timeAgo } from '../../lib/util.js';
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
  const lanes = running.length ? running : (isDownloading && dlState ? [{ id: '_primary', label: dlState.current_item_title || t('tactical.queue.downloadWord') }] : []);
  // The speed trace of the download the App pins (the panel's job), drawn in its lane
  const trace = useSpeedTrace(dlState, !!(isDownloading && dlState) && !isPaused);
  const hasList = (playlistItems && playlistItems.length > 0) || (completedItems && completedItems.length > 0)
    || (failedItems && failedItems.length > 0) || syncPlan || syncJobLabel;

  return (
    <div className="content active tq-page">
      <PageHead num="02" kicker={t('tactical.queue.kicker')} title={t('tactical.queue.title')} jp="転送">
        <div className="tq-stats" data-tour="queue-stats">
          <LabelBlock value={pad(activeCount)} caption={t('queue.stats.active')} className={activeCount ? 'live' : ''} />
          <LabelBlock value={pad(queued.length + queueCount)} caption={t('queue.stats.queued')} />
          <LabelBlock value={pad(isPaused ? activeCount : (pausedCount || 0))} caption={t('queue.stats.paused')} className={isPaused ? 'warn' : ''} />
          <LabelBlock value={pad(failedCount || 0)} caption={t('queue.stats.failed')} className={failedCount ? 'bad' : ''} />
          {playlistItems && playlistItems.length > 0 && (
            <button type="button" className="tx-btn danger" onClick={() => setPlaylistItems && setPlaylistItems(null)}>{t('tactical.queue.clearList')}</button>
          )}
        </div>
      </PageHead>

      <section className="tx-block tq-lanes" data-tour="queue-active">
        <Caption num="A" title={t('tactical.queue.lanes')} jp="稼働">{lanes.length ? <span className="tq-cap-note">{t('tactical.queue.running', { count: lanes.length })}{isPaused ? ' · ' + t('tactical.queue.hold') : ''}</span> : null}</Caption>
        {lanes.length === 0 && (
          <div className="tq-idle"><Node kind="dot" size={10} /> <span>{t('tactical.queue.lanesIdle')}</span><span className="tq-idle-sub">{t('tactical.queue.lanesIdleSub')}</span></div>
        )}
        {lanes.map((job, i) => {
          const primary = job.id === '_primary' || (dlState && dlState.job_id === job.id) || lanes.length === 1;
          const live = (activeJobs && activeJobs[job.id]) || (primary && dlState) || {};
          const pct = Number(live.pct) || 0;
          const title = live.title || live.current_item_title || jobName(job.label) || job.url;
          const thumb = live.thumb || live.current_item_thumb;
          return (
            <div key={job.id} className={'tq-lane tx-bracketed' + (isPaused ? ' paused' : '')} style={{ animationDelay: i * 50 + 'ms' }}>
              <Brackets size={9} inset={-3} />
              <RingGauge value={pct / 100} size={128} live={!isPaused} warn={isPaused}>
                <span className="tq-ring-val">{isPaused ? t('tactical.queue.hold') : Math.round(pct)}<small>{isPaused ? '' : pctSign()}</small></span>
              </RingGauge>
              <div className="tq-lane-body">
                <div className="tq-lane-top"><span className="tq-lane-id">{t('tactical.queue.lane', { n: pad(i + 1) })}</span><span className="tq-lane-type">{jobTypeName(job.type || 'feed')}</span>
                  {primary && playlistTotalCount > 1 && <span className="tq-lane-type">{t('tactical.queue.item', { n: playlistCompletedCount + 1, total: playlistTotalCount })}</span>}</div>
                <div className="tq-lane-title" title={title}>{title}</div>
                <SegBar value={pct / 100} segments={40} />
                <div className="tq-lane-reads">
                  <span><i>{t('tactical.queue.spd')}</i>{fmtSpeed(live.speed)}</span>
                  <span><i>{t('tactical.queue.eta')}</i>{fmtEta(live.eta)}</span>
                  {primary && dlState && dlState.total ? <span><i>{t('tactical.queue.rcv')}</i>{fmtBytes(dlState.downloaded)} / {fmtBytes(dlState.total)}</span> : null}
                  {primary && trace.length > 1 && <Spark samples={trace} width={300} height={26} className="live tq-lane-trace" label={t('tactical.queue.speed')} />}
                </div>
              </div>
              {thumb ? <img className="tq-lane-thumb" src={thumb} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="tq-lane-thumb ph" aria-hidden="true" />}
              <div className="tq-lane-keys">
                {primary && (isPaused ? <button type="button" className="tx-btn on" onClick={onResume}>{t('tactical.queue.resume')}</button>
                  : <button type="button" className="tx-btn" onClick={onPause}>{t('tactical.queue.pause')}</button>)}
                <button type="button" className="tx-btn danger" onClick={() => (job.id === '_primary' ? handleCancel() : handleCancelJob(job))}>{t('tactical.queue.cancel')}</button>
              </div>
            </div>
          );
        })}
      </section>

      {waiting.length > 0 && (
        <section className="tx-block tq-manifest" data-tour="queue-jobs">
          <Caption num="B" title={t('tactical.queue.manifest')} jp="待機"><span className="tq-cap-note">{t('tactical.queue.queued', { count: queued.length })}</span></Caption>
          <table className="tq-table">
            <thead><tr><th>#</th><th>{t('tactical.queue.type')}</th><th>{t('tactical.queue.job')}</th><th>{t('tactical.queue.status')}</th><th>{t('tactical.queue.order')}</th><th aria-label={t('tactical.queue.actions')} /></tr></thead>
            <tbody>
              {waiting.map((job, i) => (
                <tr key={job.id} className={job.status}>
                  <td className="num">{pad(i + 1)}</td>
                  <td className="mono">{jobTypeName(job.type || 'feed')}</td>
                  <td className="job" title={jobName(job.label) || job.url}>{jobName(job.label) || job.url}{job.error && <em title={job.error}>{job.error}</em>}</td>
                  <td>
                    {scheduled(job) ? (
                      <span className="tq-sched" title={t('queue.jobs.startsAt', { when: new Date(job.not_before * 1000).toLocaleString(dateLocale()) })}>
                        <Node kind="diamond" size={7} /> T-{clock(job.not_before)}
                        <button type="button" className="tx-btn go sm" onClick={() => startJobNow(job)}>{t('tactical.queue.startNow')}</button>
                      </span>
                    ) : job.status === 'failed' ? <Hatch>{t('queue.status.failed')}</Hatch> : <span className={'tq-status ' + job.status}>{t('queue.status.' + (job.status || 'queued'))}</span>}
                  </td>
                  <td className="tq-order">
                    {job.status === 'queued' && queuedJobsCount > 1 && (<>
                      <button type="button" title={t('queue.jobs.runEarlier')} disabled={(job.queue_position || 0) === 0} onClick={() => handleReorder(job, -1)}>▲</button>
                      <button type="button" title={t('queue.jobs.runLater')} disabled={(job.queue_position || 0) >= queuedJobsCount - 1} onClick={() => handleReorder(job, 1)}>▼</button>
                    </>)}
                  </td>
                  <td className="acts">
                    {job.status === 'queued' && <button type="button" className="tx-btn sm" title={t('queue.jobs.removeJob')} onClick={() => handleCancelJob(job)}>✕</button>}
                    {(job.status === 'failed' || job.status === 'cancelled') && <button type="button" className="tx-btn sm" title={t('queue.jobs.retryHint')} onClick={() => retryJob(job)}>{t('tactical.queue.retry')}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="tx-block tq-bay" data-tour="queue-playlist">
        <Caption num="C" title={t('tactical.queue.bay')} jp="一覧">
          {hasList && (
            <span className="tx-menu tq-tabs">
              <button type="button" className={qTab === 'pending' ? 'on' : ''} onClick={() => setQTab('pending')}>{t('tactical.queue.pending', { count: playlistItems ? playlistItems.length : 0 })}</button>
              <button type="button" className={qTab === 'completed' ? 'on' : ''} onClick={() => setQTab('completed')}>{t('tactical.queue.completed', { count: completedItems ? completedItems.length : 0 })}</button>
              {syncPlan && syncPlan.have > 0 && <button type="button" data-tour="queue-in-folder" className={qTab === 'have' ? 'on' : ''}
                title={t('queue.list.tabInFolderHint')} onClick={() => setQTab('have')}>{t('tactical.queue.inFolder', { count: syncPlan.have })}</button>}
              <button type="button" className={(qTab === 'failed' ? 'on' : '') + (failedItems && failedItems.length ? ' bad' : '')} onClick={() => setQTab('failed')}>{t('tactical.queue.failed', { count: failedItems ? failedItems.length : 0 })}</button>
            </span>
          )}
          {qTab === 'completed' && completedItems && completedItems.length > 0 && onClearCompleted && <button type="button" className="tx-btn sm danger" onClick={onClearCompleted}>{t('tactical.queue.clear')}</button>}
          {qTab === 'failed' && failedItems && failedItems.filter(i => i.url).length > 1 && <button type="button" className="tx-btn sm" onClick={handleRetryAll}>{t('tactical.queue.retryAll')}</button>}
          {qTab === 'failed' && failedItems && failedItems.length > 0 && onClearFailed && <button type="button" className="tx-btn sm danger" onClick={onClearFailed}>{t('tactical.queue.clear')}</button>}
        </Caption>
        {!hasList ? <div className="tq-idle"><Node kind="diamond" size={8} /> <span>{t('tactical.queue.bayEmpty')}</span><span className="tq-idle-sub">{t('tactical.queue.bayEmptySub')}</span></div> : (
          <>
            <SyncBanner plan={syncPlan} label={syncJobLabel} />
            {qTab === 'have' && syncPlan ? (
              <ol className="tq-list">
                {syncPlan.haveItems.map(item => (
                  <li key={item.idx + ':' + item.id}><span className="num">{pad(item.idx)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="ph" aria-hidden="true" />}
                    <span className="t">{item.title || t('common.unknown')}</span><span className="m">{t('queue.list.inFolder')}{item.duration ? ' · ' + fmtDuration(item.duration) : ''}</span></li>
                ))}
                {syncPlan.have > syncPlan.haveItems.length && <li className="tq-more">{t('tactical.queue.more', { count: syncPlan.have - syncPlan.haveItems.length })}</li>}
              </ol>
            ) : qTab === 'failed' ? (
              <ol className="tq-list">
                {(failedItems || []).map((item, i) => (
                  <li key={i}><span className="num">{pad(i + 1)}</span><Hatch>{item.reason === 'geo_blocked' ? t('queue.list.reasonGeoBlocked').replace('_', ' ') : t('queue.list.reasonError')}</Hatch>
                    <span className="t" title={item.title}>{item.hint || item.title}</span>
                    <span className="m">{timeAgo(item.failedAt)}{item.url && <button type="button" className="tx-btn sm" onClick={() => handleRetryFailed(item)}>{t('tactical.queue.retry')}</button>}</span></li>
                ))}
                {(!failedItems || failedItems.length === 0) && <li className="tq-more">{t('queue.list.noFailures')}</li>}
              </ol>
            ) : qTab === 'pending' ? (
              syncPlan && (!playlistItems || playlistItems.length === 0)
                ? <div className="tq-more">{syncPlan.new > 0 ? t('queue.list.finishing') : t('queue.list.nothingNew')}</div>
                : <PendingList items={playlistItems || []} setItems={setPlaylistItems} jobId={playlistJobId} showNotif={showNotif}
                  skipHint={syncPlan ? t('queue.list.skipHint') : null} />
            ) : (
              <ol className="tq-list">
                {(completedItems || []).map((item, i) => (
                  <li key={i}><span className="num">{pad(i + 1)}</span>
                    {item.thumbnail ? <img src={item.thumbnail} alt="" onError={e => { e.target.style.display = 'none'; }} /> : <span className="ph" aria-hidden="true" />}
                    <span className="t">{item.title || t('common.unknown')}</span>
                    <span className="m">{item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}{timeAgo(item.completedAt)}<FileActions path={item.file_path} /></span></li>
                ))}
                {(!completedItems || completedItems.length === 0) && <li className="tq-more">{t('queue.list.noCompleted')}</li>}
              </ol>
            )}
          </>
        )}
      </section>
    </div>
  );
}
