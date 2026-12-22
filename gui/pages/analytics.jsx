// ANALYTICS page — KPI cards, charts, sync health, history browser.
// The logic is useAnalyticsPage (analytics-logic.js); this file is Classic's view of it. A theme
// can register its own view of the page (gui/themes/slots.jsx, `pages: { analytics: … }`).
'use strict';

import {
  cssVar, fmtBytes, fmtSpeed, fmtEta, fmtDate, fmtPct, fmtTimestamp, timeAgo, platformTagClass, themeRgba,
} from '../lib/util.js';
import { Ico } from '../components/icons.jsx';
import { EditableStat, LineChart, Modal } from '../components/common.jsx';
import { useAnalyticsPage } from './analytics-logic.js';
import { t, tp, dateLocale } from '../lib/i18n.js';

const MONTH_LABELS = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];      // the same in French

// A history row's type and status, in words (what the database says, when it says something else)
const typeName = format => (format === 'video' || format === 'audio' ? t('analytics.types.' + format) : (format || '—').toUpperCase());
const statusName = status => (['success', 'error', 'cancelled'].includes(status) ? t('analytics.status.' + status) : (status || '').toUpperCase());
// Hours of media: 512h
const hoursOf = secs => tp('analytics.hours', { hours: Math.round((secs || 0) / 3600).toLocaleString(dateLocale()) });

// Year-in-review card — one DuckDB query of pure novelty
export function WrappedModal({ year, data, setYear, onClose }) {
  const currentYear = new Date().getFullYear();
  const maxMonthly = data && data.monthly ? Math.max(...data.monthly, 1) : 1;

  return (
    <Modal title={t('analytics.wrapped.title', { year })} onClose={onClose} footer={
      <>
        <button className="btn btn-secondary btn-sm" onClick={() => setYear(y => y - 1)}>‹ {year - 1}</button>
        {year < currentYear && (
          <button className="btn btn-secondary btn-sm" onClick={() => setYear(y => y + 1)}>{year + 1} ›</button>
        )}
        <button className="btn btn-primary btn-sm" onClick={onClose}>{t('common.close')}</button>
      </>
    }>
      {!data ? (
        <div style={{ padding: 24, textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)' }}>{t('analytics.wrapped.loading')}</div>
      ) : data.error ? (
        <div style={{ padding: 24, textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)' }}>
          {tp('analytics.wrapped.failed', { year })}
        </div>
      ) : !data.total_downloads ? (
        <div style={{ padding: 24, textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)' }}>
          {tp('analytics.wrapped.quiet', { year })}
        </div>
      ) : (
        <div style={{ fontFamily: 'var(--font-mono)' }}>
          <div className="g2" style={{ marginBottom: 10 }}>
            <div className="stat">
              <div className="stat-label">{t('analytics.wrapped.downloads')}</div>
              <div className="stat-value cyan">{data.total_downloads.toLocaleString(dateLocale())}</div>
            </div>
            <div className="stat">
              <div className="stat-label">{t('analytics.wrapped.hours')}</div>
              <div className="stat-value amber">{hoursOf(data.total_duration_seconds)}</div>
            </div>
          </div>
          <div className="g2" style={{ marginBottom: 10 }}>
            <div className="stat">
              <div className="stat-label">{t('analytics.wrapped.storage')}</div>
              <div className="stat-value green">{fmtBytes(data.total_size_bytes)}</div>
            </div>
            <div className="stat">
              <div className="stat-label">{t('analytics.successRate')}</div>
              <div className="stat-value cyan">{data.success_rate !== null ? fmtPct(data.success_rate) : '—'}</div>
            </div>
          </div>
          {(data.top_uploaders || []).length > 0 && (
            <div style={{ marginBottom: 10 }}>
              <div style={{ fontSize: 10.5, color: 'var(--accent-2)', letterSpacing: '0.1em', marginBottom: 4 }}>{t('analytics.wrapped.topChannels')}</div>
              {data.top_uploaders.map((u, i) => (
                <div key={u.uploader} style={{ display: 'flex', gap: 8, fontSize: 11, padding: '2px 0' }}>
                  <span style={{ color: 'var(--t4)', minWidth: 18 }}>#{i + 1}</span>
                  <span style={{ flex: 1, color: i === 0 ? 'var(--accent)' : 'var(--t2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{u.uploader}</span>
                  <span style={{ color: 'var(--t3)' }}>{u.count}</span>
                </div>
              ))}
            </div>
          )}
          <div style={{ marginBottom: 10 }}>
            <div style={{ fontSize: 10.5, color: 'var(--accent-2)', letterSpacing: '0.1em', marginBottom: 4 }}>{t('analytics.wrapped.months')}</div>
            <div style={{ display: 'flex', alignItems: 'flex-end', gap: 3, height: 50 }}>
              {(data.monthly || []).map((v, i) => (
                <div key={i} style={{ flex: 1, textAlign: 'center' }} title={t('analytics.downloads', { count: v })}>
                  <div style={{ height: Math.max(2, (v / maxMonthly) * 40), background: 'var(--accent)', opacity: 0.35 + (v / maxMonthly) * 0.65 }} />
                  <div style={{ fontSize: 8.5, color: 'var(--t4)', marginTop: 2 }}>{MONTH_LABELS[i]}</div>
                </div>
              ))}
            </div>
          </div>
          {data.busiest_day && (
            <div style={{ fontSize: 10.5, color: 'var(--t3)' }}>
              {tp('analytics.wrapped.busiest', {
                day: <span key="day" style={{ color: 'var(--accent)' }}>{data.busiest_day.day}</span>, count: data.busiest_day.count,
              })}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function HistoryPanel({
  historyRows: rows, historyLoading: loading, historySearch: search, historyType: typeFilter, historyOffset: offset,
  historyHasPrev, historyHasNext, searchHistory, filterHistoryType, historyPrev, historyNext, redownloadHistoryRow,
  openHistoryFile, deleteHistoryRow,
}) {
  return (
    <div className="chart-panel" style={{ marginTop: 16 }}>
      <div className="chart-title">{t('analytics.history.title')}</div>
      <div className="chart-sub">{t('analytics.history.sub')}</div>
      <div style={{ display: 'flex', gap: 8, margin: '8px 0', alignItems: 'center' }}>
        <input
          className="inp-sm" style={{ flex: 1, maxWidth: 320 }}
          placeholder={t('analytics.history.search')}
          value={search}
          onChange={e => searchHistory(e.target.value)}
        />
        <select className="sel" value={typeFilter} onChange={e => filterHistoryType(e.target.value)}>
          <option value="all">{t('analytics.types.all')}</option>
          <option value="video">{t('analytics.types.video')}</option>
          <option value="audio">{t('analytics.types.audio')}</option>
        </select>
        <span style={{ marginLeft: 'auto', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>
          {offset + 1}–{offset + rows.length}
        </span>
        <button className="btn btn-secondary btn-sm" disabled={!historyHasPrev} onClick={historyPrev}>{t('analytics.history.prev')}</button>
        <button className="btn btn-secondary btn-sm" disabled={!historyHasNext} onClick={historyNext}>{t('analytics.history.next')}</button>
      </div>
      <table className="data-table">
        <thead>
          <tr><th>{t('analytics.columns.title')}</th><th>{t('analytics.columns.type')}</th><th>{t('analytics.columns.size')}</th><th>{t('analytics.columns.date')}</th><th>{t('analytics.columns.status')}</th><th style={{ textAlign: 'right' }}>{t('analytics.columns.actions')}</th></tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.id}>
              <td style={{ maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.url}>
                {r.title || r.url || '—'}
              </td>
              <td className="mono">{typeName(r.format)}</td>
              <td className="mono">{fmtBytes(r.file_size_bytes)}</td>
              <td className="mono">{fmtDate(r.timestamp)}</td>
              <td>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, padding: '2px 6px', color: r.status === 'success' ? 'var(--success)' : 'var(--danger)', border: '1px solid', borderColor: r.status === 'success' ? 'rgba(var(--success-rgb),0.3)' : 'rgba(var(--danger-rgb),0.3)' }}
                  title={r.error_message || ''}>
                  {statusName(r.status)}
                </span>
              </td>
              <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                {r.url && <button className="btn btn-secondary btn-sm" style={{ padding: '2px 6px', fontSize: 9.5, marginRight: 4 }} title={t('analytics.history.again')} onClick={() => redownloadHistoryRow(r)}>{t('analytics.history.againButton')}</button>}
                {r.file_path && <button className="btn btn-secondary btn-sm" style={{ padding: '2px 6px', fontSize: 9.5, marginRight: 4 }} title={t('analytics.history.open')} onClick={() => openHistoryFile(r)}>{t('analytics.history.openButton')}</button>}
                <button className="btn btn-danger btn-sm" style={{ padding: '2px 6px', fontSize: 9.5 }} title={t('analytics.history.delete')} onClick={() => deleteHistoryRow(r)}>✕</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && !loading && (
        <div style={{ padding: '20px', textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>
          {t('analytics.history.none')}
        </div>
      )}
    </div>
  );
}

// The Analytics page: its logic, drawn by the theme's view (Classic's unless the theme has one)
export function AnalyticsPage({ View = ClassicAnalyticsView, ...props }) {
  const analytics = useAnalyticsPage(props);
  return <View {...analytics} />;
}

export function ClassicAnalyticsView(props) {
  const {
    range, setRange, localStats, statVal, saveOverride, hourly, dailyTrend, dailyFailures, handleExport,
    wrappedOpen, wrappedYear, wrappedData, openWrapped, closeWrapped, setWrappedYear,
  } = props;
  const platformRef = React.useRef(null);
  const donutRef = React.useRef(null);
  const totalLabel = t('analytics.total');           // drawn on a canvas: drawn again in another language

  // Draw platform bars
  React.useEffect(() => {
    const c = platformRef.current;
    if (!c || !localStats.by_platform) return;
    const data = localStats.by_platform.slice(0, 6);
    if (!data.length) return;
    const w = c.offsetWidth; c.width = w; c.height = Math.max(data.length * 22 + 16, 80);
    const ctx = c.getContext('2d');
    const maxV = Math.max(...data.map(d => d.count), 1);
    const pad = { l: 80, r: 40, t: 8, b: 8 };
    const cw = w - pad.l - pad.r;
    ctx.clearRect(0, 0, w, c.height);
    // A canvas can't resolve var(): the colours and fonts are read from the theme at draw time
    const colors = [themeRgba('--accent-rgb', 0.85), themeRgba('--accent-2-rgb', 0.85), themeRgba('--accent-3-rgb', 0.85),
      themeRgba('--success-rgb', 0.7), themeRgba('--danger-rgb', 0.7), themeRgba('--chart-axis-rgb', 0.7)];
    const mono = cssVar('--font-mono');
    data.forEach((p, i) => {
      const y = pad.t + i * 22;
      ctx.fillStyle = themeRgba('--t2-rgb', 0.5); ctx.font = '9px ' + mono; ctx.textAlign = 'right';
      ctx.fillText(p.platform || '—', pad.l - 6, y + 12);
      const bw = (p.count / maxV) * cw;
      ctx.fillStyle = themeRgba('--chart-track-rgb', 0.5); ctx.fillRect(pad.l, y, cw, 14);
      ctx.fillStyle = colors[i % colors.length]; ctx.fillRect(pad.l, y, bw, 14);
      ctx.fillStyle = themeRgba('--t1-rgb', 0.8); ctx.textAlign = 'left'; ctx.font = '8px ' + mono;
      ctx.fillText(p.count, pad.l + bw + 4, y + 11);
    });
  }, [localStats.by_platform]);

  // Draw donut
  React.useEffect(() => {
    const c = donutRef.current;
    if (!c || !localStats.storage_by_format) return;
    const data = localStats.storage_by_format.slice(0, 4);
    if (!data.length) return;
    c.width = 140; c.height = 140;
    const ctx = c.getContext('2d');
    const cx = 70, cy = 70, r = 52, ri = 34;
    const total = data.reduce((s, d) => s + d.bytes, 0) || 1;
    const colors = [themeRgba('--accent-rgb', 0.9), themeRgba('--accent-2-rgb', 0.9), themeRgba('--accent-3-rgb', 0.9), themeRgba('--success-rgb', 0.7)];
    let start = -Math.PI / 2;
    data.forEach((d, i) => {
      const sweep = (d.bytes / total) * Math.PI * 2;
      ctx.beginPath(); ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, r, start, start + sweep); ctx.closePath();
      ctx.fillStyle = colors[i]; ctx.fill();
      start += sweep;
    });
    ctx.beginPath(); ctx.arc(cx, cy, ri, 0, Math.PI * 2);
    // A canvas can't resolve var(): read the panel colour (else the hole kept the last slice's colour)
    ctx.fillStyle = cssVar('--bg1', c) || '#0C1118'; ctx.fill();
    ctx.fillStyle = themeRgba('--accent-rgb', 0.9); ctx.font = 'bold 14px ' + cssVar('--font-display'); ctx.textAlign = 'center';
    ctx.fillText(fmtBytes(total), cx, cy + 2);
    ctx.fillStyle = themeRgba('--chart-axis-rgb', 0.9); ctx.font = '8px ' + cssVar('--font-mono');
    ctx.fillText(totalLabel, cx, cy + 14);
  }, [localStats.storage_by_format, totalLabel]);

  const maxHour = Math.max(...hourly, 1);

  return (
    <div className="content active">
      <div className="vhead">
        <div>
          <div className="vlabel">{'データレイク / ' + t('analytics.label')}</div>
          <div className="vtitle"><span style={{ color: 'var(--t1)' }}>{t('analytics.title')}</span> <span className="a">{t('analytics.titleAccent')}</span></div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
          <div className="range-tabs" data-tour="analytics-range">
            {['7d','30d','all'].map(r => (
              <div key={r} className={'range-tab' + (range === r ? ' active' : '')} onClick={() => setRange(r)}>
                {t('analytics.range.' + r)}
              </div>
            ))}
          </div>
          <button className="btn btn-secondary btn-sm" data-tour="analytics-wrapped" onClick={openWrapped} title={t('analytics.wrapped.hint')}>
            {t('analytics.wrapped.button')}
          </button>
          <button className="btn btn-amber btn-sm" data-tour="analytics-export" onClick={handleExport}>
            <Ico name="download" />{' ' + t('analytics.exportCsv')}
          </button>
        </div>
      </div>

      {wrappedOpen && <WrappedModal year={wrappedYear} data={wrappedData} setYear={setWrappedYear} onClose={closeWrapped} />}

      {/* KPI CARDS — click any value to edit/override */}
      <div className="g4" style={{ marginBottom: 16 }} data-tour="analytics-stats">
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.downloads')}</div>
          <EditableStat
            value={statVal('total_downloads', localStats.total_downloads || 0)}
            colorClass="cyan"
            format={v => Number(v).toLocaleString(dateLocale())}
            onSave={v => saveOverride('total_downloads', v)}
          />
          <div className="stat-sub">{t('analytics.kpi.downloadsSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.storage')}</div>
          <EditableStat
            value={statVal('total_size_bytes', localStats.total_size_bytes || 0)}
            colorClass="amber"
            format={v => fmtBytes(Number(v))}
            onSave={v => saveOverride('total_size_bytes', v)}
          />
          <div className="stat-sub">{t('analytics.kpi.storageSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.platforms')}</div>
          <EditableStat
            value={statVal('platform_count', (localStats.by_platform || []).length)}
            colorClass="green"
            format={v => String(v)}
            onSave={v => saveOverride('platform_count', v)}
          />
          <div className="stat-sub">{t('analytics.kpi.platformsSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.speed')}</div>
          <EditableStat
            value={statVal('avg_speed_bps', localStats.avg_speed_bps || 0)}
            colorClass="cyan"
            format={v => fmtSpeed(Number(v))}
            onSave={v => saveOverride('avg_speed_bps', v)}
          />
          <div className="stat-sub">{t('analytics.kpi.speedSub')}</div>
        </div>
      </div>

      {/* HEALTH KPI ROW */}
      <div className="g4" style={{ marginBottom: 16 }}>
        <div className="stat">
          <div className="stat-label">{t('analytics.successRate')}</div>
          <div className="stat-value green">
            {localStats.success_rate !== null && localStats.success_rate !== undefined ? fmtPct(localStats.success_rate) : '—'}
          </div>
          <div className="stat-sub">{t('analytics.kpi.successSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.duration')}</div>
          <div className="stat-value cyan">
            {hoursOf(localStats.total_duration_seconds)}
          </div>
          <div className="stat-sub">{t('analytics.kpi.durationSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.failures')}</div>
          <div className="stat-value red">{(localStats.status_counts || {}).error || 0}</div>
          <div className="stat-sub">{t('analytics.kpi.failuresSub')}</div>
        </div>
        <div className="stat">
          <div className="stat-label">{t('analytics.kpi.lastSync')}</div>
          <div className="stat-value amber" style={{ fontSize: 16 }}>
            {(localStats.sync_runs || []).length ? timeAgo(localStats.sync_runs[0].synced_at) : t('analytics.kpi.never')}
          </div>
          <div className="stat-sub">{tp('analytics.kpi.syncRuns', { count: (localStats.sync_runs || []).length })}</div>
        </div>
      </div>

      {/* CHARTS ROW */}
      <div className="g2" style={{ marginBottom: 0 }} data-tour="analytics-charts">
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.trend')}</div>
          <div className="chart-sub">{tp('analytics.charts.trendSub', { span: t('analytics.span.' + range) })}</div>
          <LineChart data={dailyTrend} />
        </div>
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.formats')}</div>
          <div className="chart-sub">{t('analytics.charts.formatsSub')}</div>
          <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
            <canvas ref={donutRef} width={140} height={140} />
            <div style={{ flex: 1 }}>
              {(localStats.storage_by_format || []).slice(0, 4).map((f, i) => (
                <div key={f.format} style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t2)' }}>
                  <span>{(f.format || '—').toUpperCase()}</span>
                  <span style={{ color: 'var(--accent)' }}>{fmtBytes(f.bytes)}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="g2">
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.platforms')}</div>
          <div className="chart-sub">{t('analytics.charts.platformsSub')}</div>
          <canvas ref={platformRef} className="chart" />
        </div>
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.hours')}</div>
          <div className="chart-sub">{t('analytics.charts.hoursSub')}</div>
          <div className="heatmap">
            {hourly.map((v, i) => (
              <div
                key={i}
                className="hm-cell"
                title={String(i).padStart(2, '0') + ':00 — ' + t('analytics.downloads', { count: v })}
                style={{ background: `rgba(var(--accent-rgb),${(0.06 + (v / maxHour) * 0.9).toFixed(2)})` }}
              />
            ))}
          </div>
          <div className="hm-labels">
            <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span>
          </div>
        </div>
      </div>

      {/* STORAGE GROWTH + SPEED TREND */}
      <div className="g2">
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.growth')}</div>
          <div className="chart-sub">{t('analytics.charts.growthSub')}</div>
          <LineChart
            data={(localStats.storage_growth || []).map(d => ({ x: d.day, y: d.bytes }))}
            color="--accent-2-rgb"
            yFormat={v => fmtBytes(v)}
          />
        </div>
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.speed')}</div>
          <div className="chart-sub">{t('analytics.charts.speedSub')}</div>
          <LineChart
            data={(localStats.speed_by_day || []).map(d => ({ x: d.day, y: d.avg_bps }))}
            color="--accent-rgb"
            yFormat={v => fmtSpeed(v)}
          />
        </div>
      </div>

      {/* FAILURES + WEEK HEATMAP */}
      <div className="g2">
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.failures')}</div>
          <div className="chart-sub">{t('analytics.charts.failuresSub')}</div>
          {(localStats.failures_by_day || []).length ? (
            <LineChart
              data={dailyFailures}
              color="--danger-rgb"
            />
          ) : (
            <div style={{ padding: '30px 0', textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>
              {t('analytics.charts.noFailures')}
            </div>
          )}
        </div>
        <div className="chart-panel">
          <div className="chart-title">{t('analytics.charts.week')}</div>
          <div className="chart-sub">{t('analytics.charts.weekSub')}</div>
          {(() => {
            const grid = localStats.dow_hourly || [];
            const days = t('analytics.charts.weekdays').split(' ');          // Sunday first, as dow_hourly
            const maxC = Math.max(1, ...grid.flat());
            return (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 2, marginTop: 6 }}>
                {days.map((d, di) => (
                  <div key={d} style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                    <span style={{ fontFamily: 'var(--font-mono)', fontSize: 8.5, color: 'var(--t4)', width: 24, flexShrink: 0 }}>{d}</span>
                    {Array.from({ length: 24 }, (_, h) => {
                      const v = (grid[di] || [])[h] || 0;
                      return (
                        <div key={h} title={`${d} ${String(h).padStart(2,'0')}:00 — ${v}`}
                          style={{ flex: 1, height: 12, background: `rgba(var(--accent-rgb),${(0.05 + (v / maxC) * 0.9).toFixed(2)})` }} />
                      );
                    })}
                  </div>
                ))}
                <div className="hm-labels" style={{ paddingLeft: 26 }}>
                  <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span>
                </div>
              </div>
            );
          })()}
        </div>
      </div>

      {/* SYNC HEALTH */}
      <div className="chart-panel" style={{ marginBottom: 16 }} data-tour="analytics-sync-health">
        <div className="chart-title">{t('analytics.sync.title')}</div>
        <div className="chart-sub">{t('analytics.sync.sub')}</div>
        {(localStats.sync_runs || []).length ? (
          <table className="data-table">
            <thead>
              <tr><th>{t('analytics.sync.when')}</th><th>{t('analytics.sync.folder')}</th><th>{t('analytics.sync.new')}</th><th>{t('analytics.sync.errors')}</th><th>{t('analytics.sync.duration')}</th></tr>
            </thead>
            <tbody>
              {(localStats.sync_runs || []).map((s, i) => (
                <tr key={i}>
                  <td className="mono">{fmtTimestamp(s.synced_at)}</td>
                  <td>{s.name || '—'}</td>
                  <td className="mono" style={{ color: 'var(--success)' }}>{s.new_items ?? 0}</td>
                  <td className="mono" style={{ color: s.errors ? 'var(--danger)' : 'var(--t4)' }}>{s.errors ?? 0}</td>
                  <td className="mono">{fmtEta(s.duration_seconds || 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div style={{ padding: '20px', textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>
            {t('analytics.sync.none')}
          </div>
        )}
      </div>

      {/* RECENT DOWNLOADS TABLE */}
      <div className="chart-panel" data-tour="analytics-recent">
        <div className="chart-title">{t('analytics.recent.title')}</div>
        <div className="chart-sub">{t('analytics.recent.sub')}</div>
        <table className="data-table">
          <thead>
            <tr>
              <th>{t('analytics.columns.title')}</th>
              <th>{t('analytics.columns.platform')}</th>
              <th>{t('analytics.columns.format')}</th>
              <th>{t('analytics.columns.size')}</th>
              <th>{t('analytics.columns.date')}</th>
              <th>{t('analytics.columns.status')}</th>
            </tr>
          </thead>
          <tbody>
            {(localStats.recent_records || []).map(r => (
              <tr key={r.id}>
                <td style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {r.title || r.url || '—'}
                </td>
                <td><span className={platformTagClass(r.platform)}>{r.platform || '—'}</span></td>
                <td className="mono">{typeName(r.format)}</td>
                <td className="mono">{fmtBytes(r.file_size_bytes)}</td>
                <td className="mono">{fmtDate(r.timestamp)}</td>
                <td>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9.5, padding: '2px 6px', color: r.status === 'success' ? 'var(--success)' : 'var(--danger)', border: '1px solid', borderColor: r.status === 'success' ? 'rgba(var(--success-rgb),0.3)' : 'rgba(var(--danger-rgb),0.3)' }}>
                    {statusName(r.status)}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!(localStats.recent_records || []).length && (
          <div style={{ padding: '24px', textAlign: 'center', fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>
            {t('analytics.recent.none')}
          </div>
        )}
      </div>

      <HistoryPanel {...props} />
    </div>
  );
}
