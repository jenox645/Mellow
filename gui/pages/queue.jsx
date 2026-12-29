// QUEUE page — server job queue, active download, playlist tabs.
// The logic is useQueuePage (queue-logic.js); this file is Classic's view of it. A theme can
// register its own view of the Queue (gui/themes/slots.jsx, `pages: { queue: … }`).
'use strict';

import {
  fmtAmount, fmtBytes, fmtSpeed, fmtTotal, fmtEta, fmtDuration, fmtNumber, fmtPct, jobName, jobTypeName, timeAgo,
} from '../lib/util.js';
import { Ico } from '../components/icons.jsx';
import { FileActions, Mascot, SyncBanner } from '../components/common.jsx';
import { PendingList } from '../components/pending-list.jsx';
import { MASCOT_TIRED } from '../lib/mascots.js';
import { useQueuePage } from './queue-logic.js';
import { t, tp, dateLocale } from '../lib/i18n.js';

// The Queue: its logic, drawn by the theme's view (Classic's unless the theme has one)
export function QueuePage({ View = ClassicQueueView, ...props }) {
  const queue = useQueuePage(props);
  return <View {...queue} />;
}

export function ClassicQueueView({
  dlState, showNotif, activeJobs, playlistItems, setPlaylistItems, completedItems, failedItems, playlistTotalCount,
  playlistCompletedCount, isPaused, pausedCount, failedCount, syncJobLabel, syncPlan, playlistJobId, onPause, onResume,
  onClearCompleted, onClearFailed, isDownloading, activeCount, queueCount, queuedJobsCount, jobs, jobStatus, handleCancelJob,
  startJobNow, retryJob, handleReorder, handleCancel, qTab, setQTab, handleRetryFailed, handleRetryAll,
}) {
  const JOB_BADGE = { queued: 'queued', active: 'downloading', paused: 'paused', complete: 'completed', failed: 'failed', cancelled: 'queued' };
  const JOB_COLOR = { queued: 'var(--accent)', complete: 'var(--success)', failed: 'var(--danger)', cancelled: 'var(--t4)' };

  return (
    <div className="content active">
      <div className="vhead">
        <div>
          <div className="vlabel">{'キュー / ' + t('queue.label')}</div>
          <div className="vtitle">{t('queue.title') + ' '}<span className="c">{t('queue.titleAccent')}</span></div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
          {playlistItems && playlistItems.length > 0 && (
            <button className="btn btn-danger btn-sm" onClick={() => setPlaylistItems && setPlaylistItems(null)}>
              {t('queue.clearQueue')}
            </button>
          )}
        </div>
      </div>

      <div className="g4" style={{ marginBottom: 16 }} data-tour="queue-stats">
        <div className="stat"><div className="stat-label">{t('queue.stats.active')}</div><div className="stat-value amber">{activeCount}</div></div>
        <div className="stat" title={t('queue.stats.queuedHint')}>
          <div className="stat-label">{t('queue.stats.queued')}</div>
          <div className="stat-value cyan">{jobs.filter(j => j.status === 'queued').length + queueCount}</div>
        </div>
        <div className="stat"><div className="stat-label">{t('queue.stats.paused')}</div><div className="stat-value" style={{ color: 'var(--warn)' }}>{pausedCount}</div></div>
        <div className="stat"><div className="stat-label">{t('queue.stats.failed')}</div><div className="stat-value red">{failedCount || 0}</div></div>
      </div>

      {/* BACKEND JOB QUEUE — queued syncs / extra URLs invisible until now */}
      {jobs.length > 0 && (
        <div className="panel" style={{ marginBottom: 16 }} data-tour="queue-jobs">
          <div className="panel-hud" /><div className="panel-hud-br" />
          <div className="ph">
            <span className="ptag amber">{t('queue.jobs.tag')}</span>
            <span className="ptitle">{t('queue.jobs.title')}</span>
            <span className="psub">{tp('queue.jobs.' + (isPaused ? 'countsPaused' : 'counts'), { queued: jobs.filter(j => j.status === 'queued').length, active: jobs.filter(j => j.status === 'active').length })}</span>
          </div>
          {jobs.map(job => {
            const live = activeJobs && activeJobs[job.id];
            return (
              <div key={job.id} className="q-item" style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 14px', borderBottom: '1px solid var(--border)' }}>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--t4)', minWidth: 36 }}>{jobTypeName(job.type || 'feed')}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {jobName(job.label) || job.url}
                  </div>
                  {/* Live per-job progress — visible when downloads run concurrently */}
                  {job.status === 'active' && live && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 3 }}>
                      <div className="prog-bar" style={{ height: 3, flex: 1 }}>
                        <div className="prog-bar-fill" style={{ width: (live.pct || 0) + '%', background: isPaused ? 'var(--warn)' : undefined }} />
                      </div>
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: isPaused ? 'var(--warn)' : 'var(--accent)', flexShrink: 0 }}>
                        {tp('units.percent', { value: fmtNumber(live.pct || 0, 0) })}{isPaused ? '' : <> · {fmtSpeed(live.speed)}</>}
                      </span>
                    </div>
                  )}
                </div>
                {job.error && <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--danger)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={job.error}>{job.error}</span>}
                {job.status === 'queued' && job.not_before && job.not_before * 1000 > Date.now() ? (
                  <>
                    <span className="q-st-badge queued" style={{ color: 'var(--accent-3)' }}
                      title={t('queue.jobs.startsAt', { when: new Date(job.not_before * 1000).toLocaleString(dateLocale()) })}>
                      ⏾ {new Date(job.not_before * 1000).toLocaleTimeString(dateLocale() || [], { hour: '2-digit', minute: '2-digit' })}
                    </span>
                    <button className="btn btn-secondary btn-sm" style={{ padding: '3px 8px', fontSize: 9.5 }}
                      onClick={() => startJobNow(job)}>{t('queue.jobs.startNow')}</button>
                  </>
                ) : (
                  <span className={'q-st-badge ' + (JOB_BADGE[jobStatus(job)] || 'queued')} style={{ color: JOB_COLOR[jobStatus(job)] }}>{job.status ? t('queue.status.' + jobStatus(job)) : ''}</span>
                )}
                {job.status === 'queued' && queuedJobsCount > 1 && (
                  <span style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                    <button className="rand-step-btn" title={t('queue.jobs.runEarlier')} style={{ padding: '0 5px', fontSize: 9.5 }}
                      disabled={(job.queue_position || 0) === 0}
                      onClick={() => handleReorder(job, -1)}>▲</button>
                    <button className="rand-step-btn" title={t('queue.jobs.runLater')} style={{ padding: '0 5px', fontSize: 9.5 }}
                      disabled={(job.queue_position || 0) >= queuedJobsCount - 1}
                      onClick={() => handleReorder(job, 1)}>▼</button>
                  </span>
                )}
                {(job.status === 'queued' || job.status === 'active') && (
                  <div className="q-del" title={job.status === 'active' ? t('queue.jobs.cancelJob') : t('queue.jobs.removeJob')} onClick={() => handleCancelJob(job)}><Ico name="x" /></div>
                )}
                {(job.status === 'failed' || job.status === 'cancelled') && (
                  <button className="btn btn-secondary btn-sm" style={{ padding: '3px 8px', fontSize: 9.5 }}
                    title={t('queue.jobs.retryHint')}
                    onClick={() => retryJob(job)}>{t('queue.jobs.retry')}</button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {isDownloading && (
        <div className="panel" style={{ marginBottom: 16 }} data-tour="queue-active">
          <div className="panel-hud" /><div className="panel-hud-br" />
          <div className="ph">
            <span className="ptag">{isPaused ? t('queue.status.paused') : t('queue.now.tag')}</span>
            <span className="ptitle">{isPaused ? t('queue.now.titlePaused') : t('queue.now.title')}</span>
            <span className="psub" style={{ color: 'var(--accent)' }}>
            {playlistTotalCount > 1
              ? `${playlistCompletedCount + 1} / ${playlistTotalCount} — ${fmtPct(dlState.pct || 0, 1)}`
              : t('queue.now.complete', { pct: fmtNumber(dlState.pct || 0, 1) })}
          </span>
          </div>
          <div className="q-item row-active">
            <span className="q-drag">⋮⋮</span>
            {dlState.current_item_thumb
              ? <img src={dlState.current_item_thumb} style={{ width: 64, height: 36, objectFit: 'cover', display: 'block', borderRadius: 0, flexShrink: 0 }} onError={e => { e.target.style.display = 'none'; }} />
              : <div className="q-thumb-ph">▶</div>}
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="q-name" style={{ marginBottom: 4 }}>{dlState.current_item_title || dlState.filename || t('queue.now.downloading')}</div>
              <div className="prog-bar" style={{ height: 4 }}>
                <div className="prog-bar-fill" style={{ width: (dlState.pct || 0) + '%', background: isPaused ? 'var(--warn)' : undefined }} />
              </div>
            </div>
            <span className="q-size">{fmtTotal(dlState)}</span>
            <div className="q-status"><span className={'q-st-badge ' + (isPaused ? 'paused' : 'downloading')}>{isPaused ? t('queue.status.paused') : t('queue.status.active')}</span></div>
            {isPaused
              ? <button className="btn btn-amber btn-sm" style={{ padding: '4px 8px', fontSize: 10.5 }} onClick={onResume}>▶</button>
              : <button className="btn btn-secondary btn-sm" style={{ padding: '4px 8px', fontSize: 10.5 }} onClick={onPause}>⏸</button>}
            <div className="q-del" onClick={handleCancel}><Ico name="x" /></div>
          </div>
          <div style={{ padding: '8px 14px', borderTop: '1px solid var(--border)', display: 'flex', gap: 12, fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)' }}>
            <span>↓ <span style={{ color: 'var(--accent)' }}>{fmtSpeed(dlState.speed)}</span></span>
            <span>{t('queue.now.eta') + ' '}<span style={{ color: 'var(--accent)' }}>{fmtEta(dlState.eta)}</span></span>
            <span>{fmtAmount(dlState)}</span>
          </div>
        </div>
      )}

      {(playlistItems && playlistItems.length > 0) || (completedItems && completedItems.length > 0) || (failedItems && failedItems.length > 0) || syncPlan || syncJobLabel ? (
        <div className="panel" data-tour="queue-playlist">
          <div className="panel-hud" /><div className="panel-hud-br" />
          <div className="ph">
            <span className="ptag">{t('queue.list.tag')}</span>
            <span className="ptitle">{t('queue.list.title')}</span>
            <span className="psub">
              {qTab === 'pending' ? t('queue.list.pendingCount', { count: playlistItems ? playlistItems.length : 0 })
                : qTab === 'completed' ? t('queue.list.doneCount', { count: completedItems ? completedItems.length : 0 })
                : qTab === 'have' ? t('queue.list.inFolderCount', { count: syncPlan ? syncPlan.have : 0 })
                : t('queue.list.failedCount', { count: failedItems ? failedItems.length : 0 })}
            </span>
          </div>
          <div className="q-tabs" style={{ display: 'flex', alignItems: 'center' }}>
            <div className={'q-tab' + (qTab === 'pending' ? ' active' : '')} onClick={() => setQTab('pending')}>{t('queue.list.tabPending')}</div>
            <div className={'q-tab' + (qTab === 'completed' ? ' active' : '')} onClick={() => setQTab('completed')}>{t('queue.list.tabCompleted')}</div>
            {syncPlan && syncPlan.have > 0 && (
              <div className={'q-tab' + (qTab === 'have' ? ' active' : '')} onClick={() => setQTab('have')} data-tour="queue-in-folder"
                title={t('queue.list.tabInFolderHint')}>{tp('queue.list.tabInFolder', { count: syncPlan.have })}</div>
            )}
            <div className={'q-tab' + (qTab === 'failed' ? ' active' : '')} onClick={() => setQTab('failed')} style={failedItems && failedItems.length ? { color: 'var(--danger)' } : undefined}>
              {t('queue.list.tabFailed')}{failedItems && failedItems.length ? ' (' + failedItems.length + ')' : ''}
            </div>
            {qTab === 'completed' && completedItems && completedItems.length > 0 && onClearCompleted && (
              <span style={{ marginLeft: 'auto', cursor: 'pointer', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--danger)', padding: '0 10px' }} onClick={onClearCompleted}>{t('queue.list.clear')}</span>
            )}
            {qTab === 'failed' && failedItems && failedItems.filter(i => i.url).length > 1 && (
              <span style={{ marginLeft: 'auto', cursor: 'pointer', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--accent)', padding: '0 10px' }}
                title={t('queue.list.retryAllHint')}
                onClick={handleRetryAll}>{t('queue.list.retryAll')}</span>
            )}
            {qTab === 'failed' && failedItems && failedItems.length > 0 && onClearFailed && (
              <span style={{ marginLeft: failedItems.filter(i => i.url).length > 1 ? 0 : 'auto', cursor: 'pointer', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--danger)', padding: '0 10px' }} onClick={onClearFailed}>{t('queue.list.clear')}</span>
            )}
          </div>
          <SyncBanner plan={syncPlan} label={syncJobLabel} />
          {qTab === 'have' && syncPlan ? (
            <div className="pl-queue-list">
              {syncPlan.haveItems.map(item => (
                <div key={item.idx + ':' + item.id} className="pl-queue-item pl-queue-have">
                  <span className="pl-queue-idx">{item.idx}</span>
                  {item.thumbnail
                    ? <img src={item.thumbnail} loading="lazy" decoding="async" className="pl-queue-thumb" alt="" onError={e => { e.target.style.display = 'none'; }} />
                    : <div className="pl-queue-thumb-ph">✓</div>}
                  <div className="pl-queue-info">
                    <div className="pl-queue-title">{item.title || t('common.unknown')}</div>
                    {item.uploader && <div className="pl-queue-sub">{item.uploader}</div>}
                  </div>
                  <span className="pl-queue-dur">{item.duration ? fmtDuration(item.duration) : '—'}</span>
                  <div className="pl-queue-st"><span className="q-st-badge completed">{t('queue.list.inFolder')}</span></div>
                </div>
              ))}
              {syncPlan.have > syncPlan.haveItems.length && (
                <div style={{ padding: '8px 14px', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)', textAlign: 'center' }}>
                  {tp('queue.list.moreInFolder', { count: syncPlan.have - syncPlan.haveItems.length })}
                </div>
              )}
            </div>
          ) : qTab === 'failed' ? (
            <div className="pl-queue-list">
              {(failedItems || []).map((item, i) => (
                <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 14px', borderBottom: '1px solid var(--border)' }}>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: item.reason === 'geo_blocked' ? 'var(--warn)' : 'var(--danger)', minWidth: 70 }}>
                    {item.reason === 'geo_blocked' ? t('queue.list.reasonGeoBlocked')
                      : !item.reason || item.reason === 'error' ? t('queue.list.reasonError')
                      : item.reason.toUpperCase() /* errors.py's code (DISK_FULL, NETWORK…): a name */}
                  </span>
                  <span style={{ flex: 1, minWidth: 0, fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t2)' }} title={item.title}>
                    {item.hint && <div style={{ color: 'var(--t1)', marginBottom: 2 }}>{item.hint}</div>}
                    <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: item.hint ? 'var(--t4)' : undefined }}>{item.title}</div>
                  </span>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, color: 'var(--t4)' }}>{timeAgo(item.failedAt)}</span>
                  {item.url && (
                    <button className="btn btn-secondary btn-sm" style={{ padding: '3px 8px', fontSize: 9.5 }} onClick={() => handleRetryFailed(item)}>{t('queue.jobs.retry')}</button>
                  )}
                </div>
              ))}
              {(!failedItems || failedItems.length === 0) && (
                <div style={{ padding: '20px', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)', textAlign: 'center' }}>{t('queue.list.noFailures')}</div>
              )}
            </div>
          ) : qTab === 'pending' ? (
            <>
              {syncPlan && (!playlistItems || playlistItems.length === 0) ? (
                <div style={{ padding: '20px', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)', textAlign: 'center' }}>
                  {syncPlan.new > 0 ? t('queue.list.finishing') : t('queue.list.nothingNew')}
                </div>
              ) : (
                <PendingList items={playlistItems || []} setItems={setPlaylistItems} jobId={playlistJobId}
                  showNotif={showNotif}
                  skipHint={syncPlan ? t('queue.list.skipHint') : null} />
              )}
            </>
          ) : (
            <div className="pl-queue-list">
              {(completedItems || []).map((item, i) => (
                <div key={i} className="q-completed-item">
                  {item.thumbnail
                    ? <img src={item.thumbnail} loading="lazy" decoding="async" style={{ width: 64, height: 36, objectFit: 'cover', flexShrink: 0, borderRadius: 2 }} alt="" onError={e => { e.target.style.display='none'; }} />
                    : <div className="q-comp-thumb-ph">✓</div>}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="q-comp-title">{item.title || t('common.unknown')}</div>
                    <div className="q-comp-meta">
                      <span className="q-st-badge completed">{t('queue.list.done')}</span>
                      {' '}
                      {item.file_size ? fmtBytes(item.file_size) + ' · ' : ''}
                      {timeAgo(item.completedAt)}
                    </div>
                  </div>
                  <FileActions path={item.file_path} />
                </div>
              ))}
              {(!completedItems || completedItems.length === 0) && (
                <div style={{ padding: '20px', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)', textAlign: 'center' }}>{t('queue.list.noCompleted')}</div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="panel" data-tour="queue-playlist">
          <div className="panel-hud" /><div className="panel-hud-br" />
          <div className="ph">
            <span className="ptag">{t('queue.empty.tag')}</span>
            <span className="ptitle">{t('queue.empty.title') + ' — 待機中'}</span>
          </div>
          <div className="empty-state">
            <Mascot src={MASCOT_TIRED} className="empty-mascot tint-cyan" wrapClass="empty-mascot-wrap" style={{ width: 180 }} />
            <div className="empty-title">{t('queue.empty.headline')}</div>
            <div className="empty-sub">{t('queue.empty.sub')}</div>
          </div>
        </div>
      )}
    </div>
  );
}
