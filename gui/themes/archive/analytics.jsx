// Theme Archive's Analytics: the REPORT CARD 成績表 (gui/themes/archive/DIRECTION.md). The totals are a
// ruled grade sheet with a seal for the success rate; the days are an attendance histogram; the formats a
// hexagon chart; the sources tick bars; the hours a timetable; then the sync log, the recent records and
// the history browser. All drawn in SVG from the hook's data (useAnalyticsPage, pages/analytics-logic.js).
'use strict';

import { fmtBytes, fmtDate, fmtEta, fmtSpeed, fmtTimestamp, timeAgo } from '../../lib/util.js';
import { EditableStat, LineChart } from '../../components/common.jsx';
import { WrappedModal } from '../../pages/analytics.jsx';
import { Crops, LabelBlock, Seal, Slant } from './ornaments.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');
const DAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

// The success rate as a grade on the seal
function grade(rate) {
  if (rate == null) return '—';
  return rate >= 98 ? 'S' : rate >= 90 ? 'A' : rate >= 75 ? 'B' : rate >= 50 ? 'C' : 'D';
}

export function ArchiveAnalyticsView(props) {
  const {
    range, setRange, localStats, statVal, saveOverride, hourly, dailyTrend, dailyFailures, handleExport,
    wrappedOpen, wrappedYear, wrappedData, openWrapped, closeWrapped, setWrappedYear,
  } = props;
  const rate = localStats.success_rate ?? null;
  const syncs = localStats.sync_runs || [];

  return (
    <div className="content active ar-page ar-report-page">
      <div className="ar-report-top">
        <div className="ar-roster-tabs" role="radiogroup" aria-label="Range" data-tour="analytics-range">
          {['7d', '30d', 'all'].map(r => (
            <button key={r} type="button" role="radio" aria-checked={range === r} className={'ar-rtab' + (range === r ? ' on' : '')} onClick={() => setRange(r)}>
              <span className="ar-key-in">{r === 'all' ? 'ALL TIME' : r.toUpperCase()}</span>
            </button>
          ))}
        </div>
        <span className="ar-files-gap" />
        <Slant as="button" type="button" data-tour="analytics-wrapped" title="Year in review" onClick={openWrapped}>✦ WRAPPED</Slant>
        <Slant as="button" type="button" className="key-accent" data-tour="analytics-export" onClick={handleExport}>↓ EXPORT CSV</Slant>
      </div>

      {wrappedOpen && <WrappedModal year={wrappedYear} data={wrappedData} setYear={setWrappedYear} onClose={closeWrapped} />}

      {/* THE GRADE SHEET */}
      <section className="ar-card">
        <div className="ar-card-grid" data-tour="analytics-stats">
          <Cell label="DOWNLOADS" sub="all time">
            <EditableStat value={statVal('total_downloads', localStats.total_downloads || 0)} colorClass=""
              format={v => Number(v).toLocaleString()} onSave={v => saveOverride('total_downloads', v)} />
          </Cell>
          <Cell label="STORAGE" sub="disk usage">
            <EditableStat value={statVal('total_size_bytes', localStats.total_size_bytes || 0)} colorClass=""
              format={v => fmtBytes(Number(v))} onSave={v => saveOverride('total_size_bytes', v)} />
          </Cell>
          <Cell label="SOURCES" sub="distinct sites">
            <EditableStat value={statVal('platform_count', (localStats.by_platform || []).length)} colorClass=""
              format={v => String(v)} onSave={v => saveOverride('platform_count', v)} />
          </Cell>
          <Cell label="AVG SPEED" sub="per download">
            <EditableStat value={statVal('avg_speed_bps', localStats.avg_speed_bps || 0)} colorClass=""
              format={v => fmtSpeed(Number(v))} onSave={v => saveOverride('avg_speed_bps', v)} />
          </Cell>
        </div>
        <div className="ar-card-grid second">
          <Cell label="SUCCESS RATE" sub="cancels left out"><b>{rate != null ? rate + '%' : '—'}</b></Cell>
          <Cell label="HOURS OF MEDIA" sub="content duration"><b>{Math.round((localStats.total_duration_seconds || 0) / 3600).toLocaleString()}h</b></Cell>
          <Cell label="FAILURES" sub="errored downloads"><b className={(localStats.status_counts || {}).error ? 'bad' : ''}>{(localStats.status_counts || {}).error || 0}</b></Cell>
          <Cell label="LAST SYNC" sub={syncs.length + ' logged runs'}><b className="small">{syncs.length ? timeAgo(syncs[0].synced_at).toUpperCase() : 'NEVER'}</b></Cell>
        </div>
        <div className="ar-card-seal" title={rate != null ? 'Success rate ' + rate + '%' : 'No downloads yet'}>
          <Seal text={grade(rate)} sub="GRADE" size={128} stamp />
        </div>
      </section>

      <div className="ar-report-row" data-tour="analytics-charts">
        <section className="ar-panel wide">
          <div className="ar-sec-head">
            <LabelBlock n="01" label="ATTENDANCE" jp="出席簿" />
            <span className="ar-micro">DOWNLOADS PER DAY — {range === 'all' ? 'ALL TIME' : 'LAST ' + range.toUpperCase()}</span>
          </div>
          <Attendance days={dailyTrend} />
        </section>
        <section className="ar-panel">
          <div className="ar-sec-head">
            <LabelBlock n="02" label="FORMATS" />
            <span className="ar-micro">SPACE BY FORMAT</span>
          </div>
          <Hexagon items={(localStats.storage_by_format || []).slice(0, 6)} />
        </section>
      </div>

      <div className="ar-report-row three">
        <section className="ar-panel">
          <div className="ar-sec-head"><LabelBlock n="03" label="SOURCES" /><span className="ar-micro">DOWNLOADS BY SITE</span></div>
          <Sources items={(localStats.by_platform || []).slice(0, 7)} />
        </section>
        <section className="ar-panel">
          <div className="ar-sec-head"><LabelBlock n="04" label="TIMETABLE" /><span className="ar-micro">DAY × HOUR</span></div>
          <Timetable grid={localStats.dow_hourly || []} hourly={hourly} />
        </section>
        <section className="ar-panel ar-small-charts">
          <div className="ar-sec-head"><LabelBlock n="05" label="TRENDS" /></div>
          <div className="ar-micro">STORAGE GROWTH</div>
          <LineChart data={(localStats.storage_growth || []).map(d => ({ x: d.day, y: d.bytes }))} color="--t1-rgb" yFormat={v => fmtBytes(v)} />
          <div className="ar-micro">SPEED PER DAY</div>
          <LineChart data={(localStats.speed_by_day || []).map(d => ({ x: d.day, y: d.avg_bps }))} color="--accent-rgb" yFormat={v => fmtSpeed(v)} />
          <div className="ar-micro">FAILURES PER DAY</div>
          {(localStats.failures_by_day || []).length ? <LineChart data={dailyFailures} color="--danger-rgb" />
            : <div className="ar-empty-line">NO FAILURES IN RANGE</div>}
        </section>
      </div>

      <div className="ar-report-row">
        <section className="ar-panel" data-tour="analytics-sync-health">
          <div className="ar-sec-head"><LabelBlock n="06" label="SYNC LOG" jp="同期" /><span className="ar-micro">LAST 10 RUNS</span></div>
          {syncs.length ? (
            <table className="ar-table">
              <thead><tr><th>WHEN</th><th>FOLDER</th><th>NEW</th><th>ERRORS</th><th>TIME</th></tr></thead>
              <tbody>
                {syncs.map((s, i) => (
                  <tr key={i}>
                    <td className="mono">{fmtTimestamp(s.synced_at)}</td>
                    <td className="name">{s.name || '—'}</td>
                    <td className="mono good">{s.new_items ?? 0}</td>
                    <td className={'mono' + (s.errors ? ' bad' : ' dim')}>{s.errors ?? 0}</td>
                    <td className="mono">{fmtEta(s.duration_seconds || 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="ar-empty-line">NO SYNC RUNS LOGGED YET — RUN A VAULT OR LIBRARY SYNC</div>}
        </section>
        <section className="ar-panel wide" data-tour="analytics-recent">
          <div className="ar-sec-head"><LabelBlock n="07" label="RECENT" /><span className="ar-micro">LAST 10 RECORDS</span></div>
          <ol className="ar-done-list ar-recent">
            {(localStats.recent_records || []).map((r, i) => (
              <li key={r.id} className="ar-recent-row">
                <span className="ar-done-no">{pad(i + 1)}</span>
                <span className="ar-done-title" title={r.url}>{r.title || r.url || '—'}</span>
                <span className="ar-micro">{r.platform || '—'}</span>
                <span className="ar-file-fmt">{r.format ? r.format.toUpperCase() : '—'}</span>
                <span className="ar-file-size">{fmtBytes(r.file_size_bytes)}</span>
                <span className="ar-file-date">{fmtDate(r.timestamp)}</span>
                <span className={'ar-status ' + (r.status === 'success' ? 'good' : 'bad')}>{(r.status || '').toUpperCase()}</span>
              </li>
            ))}
            {!(localStats.recent_records || []).length && <li className="ar-empty-line">NO RECORDS YET — START DOWNLOADING TO FILL THE REPORT CARD</li>}
          </ol>
        </section>
      </div>

      <History {...props} />
    </div>
  );
}

function Cell({ label, sub, children }) {
  return (
    <div className="ar-card-cell">
      <span className="ar-micro">{label}</span>
      <div className="ar-card-value">{children}</div>
      <span className="ar-card-sub">{sub}</span>
    </div>
  );
}

// Downloads per day: one slanted bar per day on a ruled scale, the busiest day marked
function Attendance({ days }) {
  const W = 640, H = 150, base = H - 22;
  if (!days.length) return <div className="ar-empty-line">NO DOWNLOADS IN RANGE</div>;
  const max = Math.max(1, ...days.map(d => d.y));
  const step = W / days.length;
  const bw = Math.max(2, Math.min(16, step * 0.6));
  const top = days.reduce((a, d, i) => (d.y > days[a].y ? i : a), 0);
  const label = i => days[i].x.slice(5).replace('-', '/');
  const marks = days.length <= 10 ? days.map((_, i) => i) : [0, Math.floor(days.length / 2), days.length - 1];
  return (
    <svg className="ar-attend" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
      aria-label={`Downloads per day, ${days.length} days, at most ${max} a day`}>
      {[0.25, 0.5, 0.75, 1].map(f => (
        <path key={f} d={`M0 ${base - f * (base - 10)}H${W}`} stroke="var(--bg3)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      ))}
      <path d={`M0 ${base}H${W}`} stroke="var(--t1)" strokeWidth="1.25" vectorEffect="non-scaling-stroke" />
      {days.map((d, i) => {
        const h = (d.y / max) * (base - 10);
        const x = i * step + (step - bw) / 2;
        return d.y > 0 ? (
          <path key={d.x} className="ar-attend-bar" style={{ animationDelay: Math.min(i, 40) * 12 + 'ms' }}
            d={`M${x + 3} ${base - h}H${x + bw + 3}L${x + bw} ${base}H${x}Z`} fill={i === top ? 'var(--accent)' : 'var(--t1)'}>
            <title>{d.x}: {d.y}</title>
          </path>
        ) : <path key={d.x} d={`M${x} ${base - 2}H${x + bw}`} stroke="var(--border2)" strokeWidth="1" />;
      })}
      {marks.map(i => (
        <text key={i} className="ar-axis" x={i * step + step / 2} y={H - 6} textAnchor="middle">{label(i)}</text>
      ))}
      <text className="ar-axis" x={W} y={12} textAnchor="end">MAX {max}</text>
    </svg>
  );
}

// Space by format on a hexagon (a school game's stat chart): each axis a format, its share the distance
function Hexagon({ items }) {
  if (!items.length) return <div className="ar-empty-line">NO FILES YET</div>;
  const n = Math.max(3, items.length), R = 78, cx = 110, cy = 100;
  const total = items.reduce((s, d) => s + d.bytes, 0) || 1;
  const max = Math.max(...items.map(d => d.bytes), 1);
  const pt = (i, r) => {
    const a = -Math.PI / 2 + (i / n) * Math.PI * 2;
    return [cx + Math.cos(a) * r, cy + Math.sin(a) * r];
  };
  const ring = f => Array.from({ length: n }, (_, i) => pt(i, R * f).join(',')).join(' ');
  const shape = Array.from({ length: n }, (_, i) => pt(i, R * Math.max(0.06, (items[i] ? items[i].bytes : 0) / max)).join(',')).join(' ');
  return (
    <div className="ar-hex">
      <svg viewBox="0 0 220 200" width="220" height="200" role="img" aria-label="Space used by each format">
        {[0.25, 0.5, 0.75, 1].map(f => <polygon key={f} points={ring(f)} fill="none" stroke={f === 1 ? 'var(--t1)' : 'var(--bg3)'} strokeWidth={f === 1 ? 1.25 : 1} />)}
        {Array.from({ length: n }, (_, i) => <path key={i} d={`M${cx} ${cy}L${pt(i, R).join(' ')}`} stroke="var(--bg3)" strokeWidth="1" />)}
        <polygon className="ar-hex-shape" points={shape} fill="rgba(var(--accent-rgb),0.18)" stroke="var(--accent)" strokeWidth="1.5" />
        {items.map((d, i) => {
          const [x, y] = pt(i, R + 14);
          return <text key={d.format} className="ar-axis strong" x={x} y={y + 3} textAnchor={x < cx - 5 ? 'end' : x > cx + 5 ? 'start' : 'middle'}>{(d.format || '—').toUpperCase()}</text>;
        })}
      </svg>
      <ol className="ar-hex-legend">
        {items.map(d => (
          <li key={d.format}><span>{(d.format || '—').toUpperCase()}</span><b>{fmtBytes(d.bytes)}</b><i>{Math.round((d.bytes / total) * 100)}%</i></li>
        ))}
        <li className="total"><span>TOTAL</span><b>{fmtBytes(total)}</b></li>
      </ol>
    </div>
  );
}

// Downloads by site: tick bars on one scale
function Sources({ items }) {
  if (!items.length) return <div className="ar-empty-line">NO SOURCES YET</div>;
  const max = Math.max(1, ...items.map(p => p.count));
  return (
    <ol className="ar-sources">
      {items.map((p, i) => (
        <li key={p.platform || i}>
          <span className="ar-sources-name">{p.platform || '—'}</span>
          <span className="ar-sources-bar"><span style={{ transform: `scaleX(${p.count / max})`, animationDelay: i * 50 + 'ms' }} /></span>
          <b>{p.count}</b>
        </li>
      ))}
    </ol>
  );
}

// When downloads happen: a timetable of day × hour cells, inked by how many, and the hours summed below
function Timetable({ grid, hourly }) {
  const max = Math.max(1, ...grid.flat());
  const maxH = Math.max(1, ...hourly);
  return (
    <div className="ar-timetable">
      {DAYS.map((d, di) => (
        <div key={d} className="ar-tt-row">
          <span className="ar-tt-day">{d}</span>
          {Array.from({ length: 24 }, (_, h) => {
            const v = (grid[di] || [])[h] || 0;
            return <span key={h} className="ar-tt-cell" title={`${d} ${pad(h)}:00 — ${v}`}
              style={{ background: v ? `rgba(var(--t1-rgb),${(0.12 + (v / max) * 0.88).toFixed(2)})` : undefined }} />;
          })}
        </div>
      ))}
      <div className="ar-tt-row sum">
        <span className="ar-tt-day">ALL</span>
        {hourly.map((v, h) => (
          <span key={h} className="ar-tt-cell" title={`${pad(h)}:00 — ${v} downloads`}
            style={{ background: v ? `rgba(var(--accent-rgb),${(0.15 + (v / maxH) * 0.85).toFixed(2)})` : undefined }} />
        ))}
      </div>
      <div className="ar-tt-hours ar-micro"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></div>
    </div>
  );
}

function History({
  historyRows: rows, historyLoading: loading, historySearch: search, historyType: typeFilter, historyOffset: offset,
  historyHasPrev, historyHasNext, searchHistory, filterHistoryType, historyPrev, historyNext, redownloadHistoryRow,
  openHistoryFile, deleteHistoryRow,
}) {
  return (
    <section className="ar-panel ar-history">
      <Crops />
      <div className="ar-sec-head">
        <LabelBlock n="08" label="HISTORY" jp="履歴" />
        <span className="ar-micro">EVERY DOWNLOAD — SEARCH · DOWNLOAD AGAIN · OPEN</span>
      </div>
      <div className="ar-files-bar">
        <label className="ar-search">
          <span className="ar-micro">FIND</span>
          <input className="ar-field-input" placeholder="Search title / url / uploader…" value={search} onChange={e => searchHistory(e.target.value)} />
        </label>
        <span className="ar-row-items" role="radiogroup" aria-label="Type">
          {[['all', 'ALL'], ['video', 'VIDEO'], ['audio', 'AUDIO']].map(([v, t]) => (
            <button key={v} type="button" role="radio" aria-checked={typeFilter === v} className={'ar-choice' + (typeFilter === v ? ' on' : '')}
              onClick={() => filterHistoryType(v)}><span className="ar-key-in">{t}</span></button>
          ))}
        </span>
        <span className="ar-micro ar-files-count">{offset + 1}–{offset + rows.length}</span>
        <Slant as="button" type="button" disabled={!historyHasPrev} onClick={historyPrev}>‹ PREV</Slant>
        <Slant as="button" type="button" disabled={!historyHasNext} onClick={historyNext}>NEXT ›</Slant>
      </div>
      <ol className="ar-done-list ar-recent">
        {rows.map((r, i) => (
          <li key={r.id} className="ar-recent-row history">
            <span className="ar-done-no">{pad(offset + i + 1, 3)}</span>
            <span className="ar-done-title" title={r.url}>{r.title || r.url || '—'}</span>
            <span className="ar-file-fmt">{(r.format || '—').toUpperCase()}</span>
            <span className="ar-file-size">{fmtBytes(r.file_size_bytes)}</span>
            <span className="ar-file-date">{fmtDate(r.timestamp)}</span>
            <span className={'ar-status ' + (r.status === 'success' ? 'good' : 'bad')} title={r.error_message || ''}>{(r.status || '').toUpperCase()}</span>
            <span className="ar-recent-keys">
              {r.url && <button type="button" className="ar-link-btn" title="Download again" onClick={() => redownloadHistoryRow(r)}>↻ DL</button>}
              {r.file_path && <button type="button" className="ar-link-btn" title="Open file" onClick={() => openHistoryFile(r)}>▶ OPEN</button>}
              <button type="button" className="ar-link-btn danger" title="Delete record" onClick={() => deleteHistoryRow(r)}>✕</button>
            </span>
          </li>
        ))}
        {!rows.length && !loading && <li className="ar-empty-line">NO MATCHING RECORDS</li>}
      </ol>
    </section>
  );
}
