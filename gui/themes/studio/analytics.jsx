// Theme Studio's Analytics: the REPORT (gui/themes/studio/DIRECTION.md), an annual report's spread. A few
// huge figures (still editable), the days as a dot-matrix calendar and as bars on one baseline, the formats,
// sources and hours as bar lists, then the sync log, the recent records and the history.
// The logic is useAnalyticsPage (pages/analytics-logic.js).
'use strict';

import { fmtBytes, fmtDate, fmtEta, fmtSpeed, fmtTimestamp, timeAgo } from '../../lib/util.js';
import { EditableStat } from '../../components/common.jsx';
import { WrappedModal } from '../../pages/analytics.jsx';
import { DotMatrix, SectionHead } from './ornaments.jsx';

export function StudioAnalyticsView(props) {
  const {
    range, setRange, localStats, statVal, saveOverride, hourly, dailyTrend, handleExport,
    wrappedOpen, wrappedYear, wrappedData, openWrapped, closeWrapped, setWrappedYear,
  } = props;
  const syncs = localStats.sync_runs || [];
  const maxDay = Math.max(1, ...dailyTrend.map(d => d.y));
  const formats = (localStats.storage_by_format || []).slice(0, 6);
  const maxFmt = Math.max(1, ...formats.map(f => f.bytes));
  const sources = (localStats.by_platform || []).slice(0, 6);
  const maxSrc = Math.max(1, ...sources.map(s => s.count));
  const maxHour = Math.max(1, ...hourly);

  return (
    <div className="content active st-page st-report">
      <div className="st-report-top">
        <span className="st-tabs" data-tour="analytics-range" role="radiogroup" aria-label="Range">
          {['7d', '30d', 'all'].map(r => (
            <button key={r} type="button" role="radio" aria-checked={range === r} className={'st-tab' + (range === r ? ' on' : '')} onClick={() => setRange(r)}>
              {r === 'all' ? 'All time' : 'Last ' + r.replace('d', ' days')}
            </button>
          ))}
        </span>
        <button type="button" className="st-text-btn" data-tour="analytics-wrapped" title="Year in review" onClick={openWrapped}>The year, wrapped</button>
        <button type="button" className="st-btn" data-tour="analytics-export" onClick={handleExport}>Export CSV ↓</button>
      </div>
      {wrappedOpen && <WrappedModal year={wrappedYear} data={wrappedData} setYear={setWrappedYear} onClose={closeWrapped} />}

      <section className="st-figures" data-tour="analytics-stats">
        <Fig label="Downloads"><EditableStat value={statVal('total_downloads', localStats.total_downloads || 0)} colorClass="" format={v => Number(v).toLocaleString()} onSave={v => saveOverride('total_downloads', v)} /></Fig>
        <Fig label="On disk"><EditableStat value={statVal('total_size_bytes', localStats.total_size_bytes || 0)} colorClass="" format={v => fmtBytes(Number(v))} onSave={v => saveOverride('total_size_bytes', v)} /></Fig>
        <Fig label="Sources"><EditableStat value={statVal('platform_count', (localStats.by_platform || []).length)} colorClass="" format={v => String(v)} onSave={v => saveOverride('platform_count', v)} /></Fig>
        <Fig label="Average speed"><EditableStat value={statVal('avg_speed_bps', localStats.avg_speed_bps || 0)} colorClass="" format={v => fmtSpeed(Number(v))} onSave={v => saveOverride('avg_speed_bps', v)} /></Fig>
      </section>
      <dl className="st-ledger small">
        <div><dt>Success rate</dt><dd>{localStats.success_rate != null ? localStats.success_rate + ' %' : '—'}</dd></div>
        <div><dt>Hours of media</dt><dd>{Math.round((localStats.total_duration_seconds || 0) / 3600).toLocaleString()} h</dd></div>
        <div><dt>Failures</dt><dd className={(localStats.status_counts || {}).error ? 'bad' : ''}>{(localStats.status_counts || {}).error || 0}</dd></div>
        <div><dt>Last sync</dt><dd>{syncs.length ? timeAgo(syncs[0].synced_at) : 'never'}</dd></div>
      </dl>

      <section className="st-days" data-tour="analytics-charts">
        <SectionHead n="1" title="Days" aside={(range === 'all' ? 'all time' : 'last ' + range.replace('d', ' days')) + ' · at most ' + maxDay + ' a day'} />
        <div className="st-days-grid">
          <DotMatrix days={dailyTrend} />
          <div className="st-bars" role="img" aria-label="Downloads per day">
            {dailyTrend.map((d, i) => (
              <span key={d.x} className="st-bar" title={d.x + ': ' + d.y} style={{ transform: `scaleY(${d.y / maxDay})`, animationDelay: Math.min(i, 60) * 8 + 'ms' }} />
            ))}
          </div>
        </div>
      </section>

      <div className="st-report-cols">
        <section>
          <SectionHead n="2" title="Formats" aside="space" />
          <BarList rows={formats.map(f => [(f.format || '—').toUpperCase(), f.bytes / maxFmt, fmtBytes(f.bytes)])} />
        </section>
        <section>
          <SectionHead n="3" title="Sources" aside="downloads" />
          <BarList rows={sources.map(s => [s.platform || '—', s.count / maxSrc, String(s.count)])} />
        </section>
        <section>
          <SectionHead n="4" title="Hours" aside="when you download" />
          <div className="st-hours" role="img" aria-label="Downloads by hour of day">
            {hourly.map((v, h) => <span key={h} title={String(h).padStart(2, '0') + ':00 — ' + v} style={{ transform: `scaleY(${Math.max(0.02, v / maxHour)})` }} />)}
          </div>
          <div className="st-hours-axis"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></div>
        </section>
      </div>

      <div className="st-report-cols two">
        <section data-tour="analytics-sync-health">
          <SectionHead n="5" title="Sync log" aside="last 10" />
          {syncs.length ? (
            <table className="st-table">
              <thead><tr><th>When</th><th>Folder</th><th>New</th><th>Errors</th><th>Time</th></tr></thead>
              <tbody>{syncs.map((s, i) => (
                <tr key={i}><td className="num">{fmtTimestamp(s.synced_at)}</td><td>{s.name || '—'}</td><td className="num">{s.new_items ?? 0}</td>
                  <td className={'num' + (s.errors ? ' bad' : '')}>{s.errors ?? 0}</td><td className="num">{fmtEta(s.duration_seconds || 0)}</td></tr>
              ))}</tbody>
            </table>
          ) : <p className="st-note">No sync has run yet.</p>}
        </section>
        <section data-tour="analytics-recent">
          <SectionHead n="6" title="Recent" aside="last 10" />
          <ol className="st-list">
            {(localStats.recent_records || []).map((r, i) => (
              <li key={r.id} className="st-rec"><span className="st-list-n">{i + 1}</span><span className="st-list-t" title={r.url}>{r.title || r.url || '—'}</span>
                <span className="st-list-m">{[r.platform, r.format ? r.format.toUpperCase() : null, fmtBytes(r.file_size_bytes), fmtDate(r.timestamp)].filter(Boolean).join(' · ')}</span>
                <span className={'st-status ' + (r.status === 'success' ? 'good' : 'bad')}>{r.status}</span></li>
            ))}
            {!(localStats.recent_records || []).length && <li className="st-note">No records yet.</li>}
          </ol>
        </section>
      </div>
      <History {...props} />
    </div>
  );
}

function Fig({ label, children }) {
  return <div className="st-figure"><div className="st-figure-v">{children}</div><span>{label}</span></div>;
}

function BarList({ rows }) {
  if (!rows.length) return <p className="st-note">Nothing yet.</p>;
  return (
    <ol className="st-barlist">
      {rows.map(([name, v, fig], i) => (
        <li key={name + i}><span>{name}</span><i><b style={{ transform: `scaleX(${v})`, animationDelay: i * 40 + 'ms' }} /></i><em>{fig}</em></li>
      ))}
    </ol>
  );
}

function History({
  historyRows: rows, historyLoading: loading, historySearch: search, historyType: typeFilter, historyOffset: offset,
  historyHasPrev, historyHasNext, searchHistory, filterHistoryType, historyPrev, historyNext, redownloadHistoryRow,
  openHistoryFile, deleteHistoryRow,
}) {
  return (
    <section className="st-history">
      <SectionHead n="7" title="History" aside={(offset + 1) + '–' + (offset + rows.length)} />
      <div className="st-files-bar">
        <label className="st-find"><span>Find</span>
          <input className="st-field" placeholder="Title, link or uploader" value={search} onChange={e => searchHistory(e.target.value)} /></label>
        <span className="st-tabs">
          {[['all', 'All'], ['video', 'Video'], ['audio', 'Audio']].map(([v, t]) => (
            <button key={v} type="button" className={'st-tab' + (typeFilter === v ? ' on' : '')} onClick={() => filterHistoryType(v)}>{t}</button>
          ))}
        </span>
        <span className="st-tabs st-push">
          <button type="button" className="st-text-btn" disabled={!historyHasPrev} onClick={historyPrev}>← Previous</button>
          <button type="button" className="st-text-btn" disabled={!historyHasNext} onClick={historyNext}>Next →</button>
        </span>
      </div>
      <ol className="st-list">
        {rows.map((r, i) => (
          <li key={r.id} className="st-rec"><span className="st-list-n">{offset + i + 1}</span><span className="st-list-t" title={r.url}>{r.title || r.url || '—'}</span>
            <span className="st-list-m">{[(r.format || '—').toUpperCase(), fmtBytes(r.file_size_bytes), fmtDate(r.timestamp)].join(' · ')}</span>
            <span className="st-rec-keys">
              <span className={'st-status ' + (r.status === 'success' ? 'good' : 'bad')} title={r.error_message || ''}>{r.status}</span>
              {r.url && <button type="button" className="st-text-btn" title="Download again" onClick={() => redownloadHistoryRow(r)}>Again</button>}
              {r.file_path && <button type="button" className="st-text-btn" title="Open file" onClick={() => openHistoryFile(r)}>Open</button>}
              <button type="button" className="st-x" title="Delete record" onClick={() => deleteHistoryRow(r)}>×</button>
            </span></li>
        ))}
        {!rows.length && !loading && <li className="st-note">No matching records.</li>}
      </ol>
    </section>
  );
}
