// Theme Tactical's Analytics: INTEL, an after-action report (gui/themes/tactical/DIRECTION.md). The success
// rate is the main ring and the totals a readout bank beside it; the days are LED columns (failures stacked
// in red on top); the hours a dial of day × hour rings; the formats concentric arcs; the sources segment
// bars; the trends framed traces; then the sortie log (syncs), the latest records and the archive log
// (the history browser). ✦ WRAPPED opens the annual debrief. All of it is drawn in SVG from the hook's data
// (useAnalyticsPage, pages/analytics-logic.js): this view calls no API.
'use strict';

import { fmtBytes, fmtChartDay, fmtDate, fmtEta, fmtNumber, fmtPct, fmtSpeed, fmtTimestamp, pctSign, timeAgo } from '../../lib/util.js';
import { dateLocale, t, tp } from '../../lib/i18n.js';
import { EditableStat } from '../../components/common.jsx';
import { Brackets, Caption, LabelBlock, Node, Reg, RingGauge, SegBar, Spark } from './ornaments.jsx';
import { PageHead } from './feed.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');
// Sunday first, as the server counts them
const dayNames = () => t('analytics.charts.weekdays').split(' ');
const TAU = Math.PI * 2;

export function TacticalAnalyticsView(props) {
  const {
    range, setRange, localStats: s, statVal, saveOverride, hourly, dailyTrend, dailyFailures, handleExport,
    wrappedOpen, wrappedYear, wrappedData, openWrapped, closeWrapped, setWrappedYear,
  } = props;
  const rate = s.success_rate ?? null;
  const syncs = s.sync_runs || [];
  const errors = (s.status_counts || {}).error || 0;
  const inRange = dailyTrend.reduce((n, d) => n + d.y, 0);
  const rangeName = t('tactical.analytics.span' + (range === 'all' ? t('tactical.analytics.typeAll') : range));

  return (
    <div className="content active">
      <div className="tx-page ta">
        <PageHead num="04" kicker={t('tactical.analytics.kicker')} title={t('tactical.analytics.title')} jp="戦果">
          <div className="tx-menu" role="radiogroup" aria-label={t('tactical.analytics.range')} data-tour="analytics-range">
            {[['7d', t('tactical.analytics.range7d')], ['30d', t('tactical.analytics.range30d')], ['all', t('tactical.analytics.rangeAll')]].map(([k, name]) => (
              <button key={k} type="button" role="radio" aria-checked={range === k} className={range === k ? 'hot' : ''}
                onClick={() => setRange(k)}>{name}</button>
            ))}
          </div>
          <button type="button" className="tx-btn" data-tour="analytics-wrapped" title={t('tactical.analytics.wrappedHint')} onClick={openWrapped}>{t('tactical.analytics.wrapped')}</button>
          <button type="button" className="tx-btn go" data-tour="analytics-export" onClick={handleExport}>{t('tactical.analytics.export')}</button>
        </PageHead>

        {wrappedOpen && <Debrief year={wrappedYear} data={wrappedData} setYear={setWrappedYear} onClose={closeWrapped} />}

        {/* The readout bank: the success ring and eight readouts */}
        <section className="tx-block ta-bank tx-bracketed" data-tour="analytics-stats">
          <Brackets />
          <div className="ta-rate">
            <RingGauge value={(rate ?? 0) / 100} size={196} live={rate != null}>
              <span className="ta-rate-val">{rate != null ? fmtNumber(rate) : '—'}<small>{rate != null ? pctSign() : ''}</small></span>
              <span className="tx-micro">{t('tactical.analytics.successRate')}</span>
            </RingGauge>
            <span className="ta-rate-note">{t('tactical.analytics.cancelsOut')}</span>
          </div>
          <div className="ta-reads">
            <Read n="R1" label={t('tactical.analytics.downloads')} sub={t('tactical.analytics.allTime')}>
              <EditableStat value={statVal('total_downloads', s.total_downloads || 0)} colorClass=""
                format={v => Number(v).toLocaleString(dateLocale())} onSave={v => saveOverride('total_downloads', v)} />
            </Read>
            <Read n="R2" label={t('tactical.analytics.storage')} sub={t('tactical.analytics.onDisk')}>
              <EditableStat value={statVal('total_size_bytes', s.total_size_bytes || 0)} colorClass=""
                format={v => fmtBytes(Number(v))} onSave={v => saveOverride('total_size_bytes', v)} />
            </Read>
            <Read n="R3" label={t('tactical.analytics.sources')} sub={t('tactical.analytics.distinctSites')}>
              <EditableStat value={statVal('platform_count', (s.by_platform || []).length)} colorClass=""
                format={v => String(v)} onSave={v => saveOverride('platform_count', v)} />
            </Read>
            <Read n="R4" label={t('tactical.analytics.avgSpeed')} sub={t('tactical.analytics.perDownload')}>
              <EditableStat value={statVal('avg_speed_bps', s.avg_speed_bps || 0)} colorClass=""
                format={v => fmtSpeed(Number(v))} onSave={v => saveOverride('avg_speed_bps', v)} />
            </Read>
            <Read n="R5" label={t('tactical.analytics.mediaTime')} sub={t('tactical.analytics.hoursOf')}>
              <b>{Math.round((s.total_duration_seconds || 0) / 3600).toLocaleString(dateLocale())}<small>{'H'}</small></b>
            </Read>
            <Read n="R6" label={t('tactical.analytics.failures')} sub={t('tactical.analytics.errored')} tone={errors ? 'bad' : ''}><b>{errors.toLocaleString(dateLocale())}</b></Read>
            <Read n="R7" label={t('tactical.analytics.inRange')} sub={rangeName.toLowerCase()}><b>{inRange.toLocaleString(dateLocale())}</b></Read>
            <Read n="R8" label={t('tactical.analytics.lastSync')} sub={t('tactical.analytics.runs', { count: syncs.length })}>
              <b className="small">{syncs.length ? timeAgo(syncs[0].synced_at).toUpperCase() : t('tactical.analytics.never')}</b>
            </Read>
          </div>
        </section>

        <div className="ta-charts" data-tour="analytics-charts">
          <section className="tx-block ta-tempo-block">
            <Caption num="A" title={t('tactical.analytics.tempo')} jp="作戦テンポ"><span className="tx-micro">{t('tactical.analytics.tempoSub', { span: rangeName })}</span></Caption>
            <Tempo days={dailyTrend} fails={dailyFailures} />
            <div className="ta-legend"><i className="ok" />{t('tactical.analytics.legendDone')}<i className="bad" />{t('tactical.analytics.legendFailed')}<i className="peak" />{t('tactical.analytics.legendPeak')}</div>
          </section>
          <section className="tx-block ta-dial-block">
            <Caption num="B" title={t('tactical.analytics.hourDial')} jp="時刻" />
            <HourDial grid={s.dow_hourly || []} hourly={hourly} />
          </section>
          <section className="tx-block ta-payload-block">
            <Caption num="C" title={t('tactical.analytics.payload')} jp="形式"><span className="tx-micro">{t('tactical.analytics.payloadSub')}</span></Caption>
            <Payload items={(s.storage_by_format || []).slice(0, 5)} />
          </section>
          <section className="tx-block ta-targets-block">
            <Caption num="D" title={t('tactical.analytics.sources')} jp="出所"><span className="tx-micro">{t('tactical.analytics.bySite')}</span></Caption>
            <Targets items={(s.by_platform || []).slice(0, 7)} />
          </section>
          <section className="tx-block ta-trends-block">
            <Caption num="E" title={t('tactical.analytics.trends')} jp="推移" />
            <Trend label={t('tactical.analytics.growth')} samples={(s.storage_growth || []).map(d => d.bytes)} fmt={fmtBytes} />
            <Trend label={t('tactical.analytics.speedPerDay')} samples={(s.speed_by_day || []).map(d => d.avg_bps)} fmt={fmtSpeed} hot />
            <Trend label={t('tactical.analytics.failuresPerDay')} samples={(s.failures_by_day || []).length ? dailyFailures.map(d => d.y) : []}
              fmt={v => String(v)} bad empty={t('tactical.analytics.noFailures')} />
          </section>
        </div>

        <div className="ta-logs">
          <section className="tx-block" data-tour="analytics-sync-health">
            <Caption num="F" title={t('tactical.analytics.sorties')} jp="同期"><span className="tx-micro">{t('tactical.analytics.sortiesSub', { count: syncs.length || 10 })}</span></Caption>
            {syncs.length ? (
              <table className="ta-table">
                <thead><tr><th /><th>{t('tactical.analytics.when')}</th><th>{t('tactical.analytics.folder')}</th><th className="r">{t('tactical.analytics.new')}</th><th className="r">{t('tactical.analytics.err')}</th><th className="r">{t('tactical.analytics.time')}</th></tr></thead>
                <tbody>
                  {syncs.map((r, i) => (
                    <tr key={i}>
                      <td className="mk"><Node kind="diamond" size={8} filled={!!(r.new_items || r.errors)} className={r.errors ? 'bad' : r.new_items ? 'hot' : ''} /></td>
                      <td className="mono">{fmtTimestamp(r.synced_at)}</td>
                      <td className="name">{r.name || '—'}</td>
                      <td className="mono r good">{r.new_items ?? 0}</td>
                      <td className={'mono r' + (r.errors ? ' bad' : ' dim')}>{r.errors ?? 0}</td>
                      <td className="mono r">{fmtEta(r.duration_seconds || 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <Empty>{t('tactical.analytics.noSyncs')}</Empty>}
          </section>
          <section className="tx-block" data-tour="analytics-recent">
            <Caption num="G" title={t('tactical.analytics.latest')} jp="最新"><span className="tx-micro">{t('tactical.analytics.latestSub')}</span></Caption>
            <ol className="ta-rows">
              {(s.recent_records || []).map((r, i) => (
                <li key={r.id}>
                  <span className="num">{pad(i + 1)}</span>
                  <span className="t" title={r.url}>{r.title || r.url || '—'}</span>
                  <span className="m">{(r.platform || '—').toUpperCase()}</span>
                  <span className="m">{r.format ? r.format.toUpperCase() : '—'}</span>
                  <span className="m r">{fmtBytes(r.file_size_bytes)}</span>
                  <span className={'st ' + (r.status === 'success' ? 'good' : 'bad')}>{r.status === 'success' ? 'OK' : t('analytics.status.' + (r.status || 'error'))}</span>
                </li>
              ))}
              {!(s.recent_records || []).length && <li className="empty"><Empty>{t('tactical.analytics.noRecords')}</Empty></li>}
            </ol>
          </section>
        </div>

        <History {...props} />
      </div>
    </div>
  );
}

function Empty({ children }) {
  return <div className="ta-empty"><Reg size={9} /><span>{children}</span></div>;
}

function Read({ n, label, sub, tone = '', children }) {
  return (
    <div className={'ta-read ' + tone}>
      <span className="ta-read-top"><span className="ta-read-n">{n}</span><span className="tx-micro">{label}</span></span>
      <div className="ta-read-val">{children}</div>
      <span className="ta-read-sub">{sub}</span>
    </div>
  );
}

// Downloads per day as LED columns: one lit segment per share of the busiest day, the failed ones stacked
// in red on top, the busiest day in the accent. Uniformly scaled (no stretched text).
function Tempo({ days, fails }) {
  if (!days.length) return <Empty>{t('tactical.analytics.noDownloads')}</Empty>;
  const failBy = new Map(fails.map(d => [d.x, d.y]));
  const max = Math.max(1, ...days.map(d => d.y + (failBy.get(d.x) || 0)));
  const SEG = 16, W = 760, H = 262, top = 14, base = H - 24, left = 34;
  const step = (W - left) / days.length;
  const bw = Math.max(3, Math.min(16, step * 0.62));
  const segH = (base - top) / SEG;
  const peak = days.reduce((a, d, i) => (d.y > days[a].y ? i : a), 0);
  const label = i => fmtChartDay(days[i].x, '/');
  const marks = days.length <= 8 ? days.map((_, i) => i) : [0, Math.floor(days.length / 3), Math.floor((2 * days.length) / 3), days.length - 1];
  return (
    <svg className="ta-tempo" viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={t('tactical.analytics.tempoLabel', { count: days.length, max })}>
      {[0, 0.5, 1].map(f => {
        const y = base - f * (base - top);
        return (
          <g key={f}>
            <line className={f ? 'ta-grid' : 'ta-base'} x1={left} x2={W} y1={y} y2={y} />
            <text className="ta-axis" x={left - 8} y={y + 3} textAnchor="end">{Math.round(max * f)}</text>
          </g>
        );
      })}
      {days.map((d, i) => {
        const bad = failBy.get(d.x) || 0;
        const ok = d.y ? Math.max(1, Math.round((d.y / max) * SEG)) : 0;
        const err = bad ? Math.max(1, Math.round((bad / max) * SEG)) : 0;
        const x = left + i * step + (step - bw) / 2;
        const cells = [];
        for (let k = 0; k < Math.min(SEG, ok + err); k++) {
          cells.push(<rect key={k} x={x} y={base - (k + 1) * segH + 1.5} width={bw} height={segH - 2.5}
            className={k >= ok ? 'bad' : i === peak ? 'peak' : 'ok'} style={{ '--k': k }} />);
        }
        return (
          <g key={d.x} className="ta-col" style={{ '--i': Math.min(i, 45) }}>
            <title>{t(bad ? 'tactical.analytics.dayTipFailed' : 'tactical.analytics.dayTip', { day: d.x, done: d.y, failed: bad })}</title>
            <rect className="ta-col-hit" x={left + i * step} y={top} width={step} height={base - top} />
            {cells.length ? cells : <rect className="zero" x={x} y={base - 1} width={bw} height={1} />}
          </g>
        );
      })}
      {marks.map(i => (
        <text key={i} className="ta-axis" x={left + i * step + step / 2} y={H - 6} textAnchor="middle">{label(i)}</text>
      ))}
    </svg>
  );
}

// When downloads happen: a 24-hour dial, one ring per weekday (Sunday inside, Saturday outside) cut into
// hour cells inked by how many, the sum of every day on the outer ring in the accent, the peak hour inside
function HourDial({ grid, hourly }) {
  const S = 300, c = S / 2, r0 = 38, dr = 10.5, gap = 0.012;
  const max = Math.max(1, ...grid.flat());
  const maxH = Math.max(1, ...hourly);
  const total = hourly.reduce((a, b) => a + b, 0);
  const peak = hourly.indexOf(Math.max(...hourly));
  const pt = (a, r) => [c + r * Math.cos(a), c + r * Math.sin(a)];
  const cell = (ri, ro, h) => {
    const a0 = (h / 24) * TAU - Math.PI / 2 + gap, a1 = ((h + 1) / 24) * TAU - Math.PI / 2 - gap;
    const [x1, y1] = pt(a0, ro), [x2, y2] = pt(a1, ro), [x3, y3] = pt(a1, ri), [x4, y4] = pt(a0, ri);
    return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${ro} ${ro} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}L${x3.toFixed(2)} ${y3.toFixed(2)}A${ri} ${ri} 0 0 0 ${x4.toFixed(2)} ${y4.toFixed(2)}Z`;
  };
  const sumIn = r0 + 7 * dr + 5, sumOut = sumIn + 10;
  return (
    <div className="ta-dial">
      <svg viewBox={`0 0 ${S} ${S}`} width={S} height={S} role="img"
        aria-label={total ? t('tactical.analytics.dialLabel', { hour: pad(peak) }) : t('tactical.analytics.dialNone')}>
        {dayNames().map((d, di) => Array.from({ length: 24 }, (_, h) => {
          const v = (grid[di] || [])[h] || 0;
          return (
            <path key={d + h} className="ta-dial-cell" d={cell(r0 + di * dr, r0 + (di + 1) * dr - 1.5, h)}
              style={{ fill: v ? `rgba(var(--t1-rgb),${(0.14 + (v / max) * 0.86).toFixed(2)})` : undefined, '--h': h }}>
              <title>{d} {pad(h)}:00 — {v}</title>
            </path>
          );
        }))}
        {hourly.map((v, h) => (
          <path key={'s' + h} className={'ta-dial-sum' + (h === peak && total ? ' peak' : '')} d={cell(sumIn, sumOut, h)}
            style={{ fill: v ? `rgba(var(--accent-rgb),${(0.2 + (v / maxH) * 0.8).toFixed(2)})` : undefined, '--h': h }}>
            <title>{t('tactical.analytics.hourTip', { hour: pad(h), count: v })}</title>
          </path>
        ))}
        {Array.from({ length: 24 }, (_, h) => {
          const a = (h / 24) * TAU - Math.PI / 2;
          const [x1, y1] = pt(a, sumOut + 3), [x2, y2] = pt(a, sumOut + (h % 6 ? 6 : 10));
          return <line key={'t' + h} className={'ta-dial-tick' + (h % 6 ? '' : ' maj')} x1={x1} y1={y1} x2={x2} y2={y2} />;
        })}
        {[0, 6, 12, 18].map(h => {
          const [x, y] = pt((h / 24) * TAU - Math.PI / 2, sumOut + 19);
          return <text key={'l' + h} className="ta-axis strong" x={x} y={y + 3} textAnchor="middle">{pad(h)}</text>;
        })}
      </svg>
      <div className="ta-dial-mid">
        <b>{total ? pad(peak) + ':00' : '--:--'}</b>
        <span className="tx-micro">{t('tactical.analytics.peakHour')}</span>
      </div>
      <div className="ta-dial-key tx-micro">{t('tactical.analytics.dialKey')}</div>
    </div>
  );
}

// Space by format: one arc per format on concentric tracks (270°, like the ring gauge), the biggest in the
// accent; the arcs draw on once (stroke-dashoffset)
function Payload({ items }) {
  if (!items.length) return <Empty>{t('tactical.analytics.noFiles')}</Empty>;
  const S = 196, c = S / 2, START = 135, SWEEP = 270;
  const total = items.reduce((n, d) => n + d.bytes, 0) || 1;
  // dash = its share of the track, gap longer than the track: dashoffset share → 0 draws it on
  const share = d => Math.max(0.004, d.bytes / total).toFixed(4);
  const pt = (deg, r) => [c + r * Math.cos((deg * Math.PI) / 180), c + r * Math.sin((deg * Math.PI) / 180)];
  const arc = (r, sweep) => {
    const [x1, y1] = pt(START, r), [x2, y2] = pt(START + sweep, r);
    return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${r} ${r} 0 ${sweep > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
  };
  return (
    <div className="ta-payload">
      <svg viewBox={`0 0 ${S} ${S}`} width={S} height={S} role="img" aria-label={t('tactical.analytics.payloadLabel')}>
        {items.map((d, i) => {
          const r = 88 - i * 15;
          return (
            <g key={d.format || i}>
              <path className="ta-pl-track" d={arc(r, SWEEP)} />
              <path className={'ta-pl-val' + (i === 0 ? ' hot' : '')} d={arc(r, SWEEP)} pathLength="1"
                style={{ strokeDasharray: `${share(d)} 2`, '--s': share(d), '--i': i }} />
            </g>
          );
        })}
        <text className="ta-axis" x={c} y={S - 10} textAnchor="middle">{t('tactical.analytics.shareOf', { size: fmtBytes(total) })}</text>
      </svg>
      <ol className="ta-pl-legend">
        {items.map((d, i) => (
          <li key={d.format || i} className={i === 0 ? 'hot' : ''}>
            <span className="ring">R{i + 1}</span>
            <span className="f">{(d.format || '—').toUpperCase()}</span>
            <b>{fmtBytes(d.bytes)}</b>
            <i>{fmtPct(Math.round((d.bytes / total) * 100))}</i>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Targets({ items }) {
  if (!items.length) return <Empty>{t('tactical.analytics.noSources')}</Empty>;
  const max = Math.max(1, ...items.map(p => p.count));
  return (
    <ol className="ta-targets">
      {items.map((p, i) => (
        <li key={p.platform || i}>
          <span className="num">{pad(i + 1)}</span>
          <span className="t">{p.platform || '—'}</span>
          <SegBar value={p.count / max} segments={22} className={i === 0 ? 'hot' : ''} />
          <b>{p.count.toLocaleString(dateLocale())}</b>
        </li>
      ))}
    </ol>
  );
}

function Trend({ label, samples, fmt, hot = false, bad = false, empty }) {
  const last = samples.length ? samples[samples.length - 1] : null;
  return (
    <div className={'ta-trend' + (hot ? ' hot' : '') + (bad ? ' bad' : '')}>
      <div className="ta-trend-head"><span className="tx-micro">{label}</span><b>{last == null ? '—' : fmt(last)}</b></div>
      {samples.length ? <Spark samples={samples} width={300} height={34} className={hot ? 'live' : ''} />
        : <Empty>{empty || t('tactical.analytics.noData')}</Empty>}
    </div>
  );
}

function History({
  historyRows: rows, historyLoading: loading, historySearch: search, historyType: typeFilter, historyOffset: offset,
  historyHasPrev, historyHasNext, searchHistory, filterHistoryType, historyPrev, historyNext, redownloadHistoryRow,
  openHistoryFile, deleteHistoryRow,
}) {
  return (
    <section className="tx-block ta-history tx-bracketed">
      <Brackets />
      <Caption num="H" title={t('tactical.analytics.archive')} jp="履歴"><span className="tx-micro">{t('tactical.analytics.archiveSub')}</span></Caption>
      <div className="ta-hbar">
        <label className="ta-find">
          <span className="ta-find-p" aria-hidden="true">{'>'}</span>
          <input className="ta-find-in" placeholder={t('tactical.analytics.searchHint')} value={search} spellCheck={false}
            onChange={e => searchHistory(e.target.value)} aria-label={t('tactical.analytics.searchLabel')} />
        </label>
        <div className="tx-menu" role="radiogroup" aria-label={t('tactical.analytics.type')}>
          {[['all', t('tactical.analytics.typeAll')], ['video', t('tactical.analytics.typeVideo')], ['audio', t('tactical.analytics.typeAudio')]].map(([v, name]) => (
            <button key={v} type="button" role="radio" aria-checked={typeFilter === v} className={typeFilter === v ? 'hot' : ''}
              onClick={() => filterHistoryType(v)}>{name}</button>
          ))}
        </div>
        <span className="tx-micro ta-hcount">{rows.length ? `${offset + 1}–${offset + rows.length}` : '0'}</span>
        <button type="button" className="tx-btn sm" disabled={!historyHasPrev} onClick={historyPrev}>{t('tactical.analytics.prev')}</button>
        <button type="button" className="tx-btn sm" disabled={!historyHasNext} onClick={historyNext}>{t('tactical.analytics.next')}</button>
      </div>
      <table className="ta-table ta-htable">
        <thead><tr><th>#</th><th>{t('tactical.analytics.colTitle')}</th><th>{t('tactical.analytics.colFormat')}</th><th className="r">{t('tactical.analytics.colSize')}</th><th>{t('tactical.analytics.colDate')}</th><th>{t('tactical.analytics.colStatus')}</th><th /></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id}>
              <td className="num">{pad(offset + i + 1, 3)}</td>
              <td className="name" title={r.url}>{r.title || r.url || '—'}</td>
              <td className="mono">{(r.format || '—').toUpperCase()}</td>
              <td className="mono r">{fmtBytes(r.file_size_bytes)}</td>
              <td className="mono">{fmtDate(r.timestamp)}</td>
              <td className={'mono ' + (r.status === 'success' ? 'good' : 'bad')} title={r.error_message || ''}>{t('analytics.status.' + (r.status || 'error'))}</td>
              <td className="acts">
                <span className="tx-menu">
                  {r.url && <button type="button" title={t('tactical.analytics.againHint')} onClick={() => redownloadHistoryRow(r)}>{t('tactical.analytics.again')}</button>}
                  {r.file_path && <button type="button" title={t('tactical.analytics.openHint')} onClick={() => openHistoryFile(r)}>{t('tactical.analytics.open')}</button>}
                  <button type="button" className="bad" title={t('tactical.analytics.deleteHint')} aria-label={t('tactical.analytics.deleteHint')} onClick={() => deleteHistoryRow(r)}>✕</button>
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && !loading && <Empty>{t('tactical.analytics.noMatch')}</Empty>}
    </section>
  );
}

// ✦ WRAPPED as Tactical's annual debrief: the year's success ring, readouts, month columns, top channels
function Debrief({ year, data, setYear, onClose }) {
  React.useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  const thisYear = new Date().getFullYear();
  const months = (data && data.monthly) || [];
  const maxM = Math.max(1, ...months);
  const ups = (data && data.top_uploaders) || [];
  const maxU = Math.max(1, ...ups.map(u => u.count));
  const msg = !data ? t('tactical.analytics.debriefLoading', { year }) : data.error ? t('tactical.analytics.debriefFailed', { year })
    : !data.total_downloads ? t('tactical.analytics.debriefQuiet', { year }) : null;
  return (
    <div className="ta-debrief-veil" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="ta-debrief tx-bracketed" role="dialog" aria-modal="true" aria-label={'Mellow Wrapped ' + year}>
        <Brackets size={14} inset={-7} />
        <div className="ta-debrief-top">
          <span className="tx-micro">{t('tactical.analytics.debrief')} // 年次報告</span>
          <span className="ta-debrief-title">{tp('tactical.analytics.debriefTitle', { year: <b key="year">{year}</b> })}</span>
          <button type="button" className="ta-debrief-x" aria-label={t('tactical.analytics.close')} onClick={onClose}>✕</button>
        </div>
        {msg ? <div className="ta-debrief-msg"><Reg size={9} />{msg}</div> : (
          <div className="ta-debrief-body">
            <div className="ta-debrief-ring">
              <RingGauge value={(data.success_rate ?? 0) / 100} size={176} live>
                <span className="ta-rate-val">{data.success_rate != null ? fmtNumber(data.success_rate) : '—'}<small>{data.success_rate != null ? pctSign() : ''}</small></span>
                <span className="tx-micro">{t('tactical.analytics.success')}</span>
              </RingGauge>
            </div>
            <div className="ta-debrief-reads">
              <LabelBlock value={data.total_downloads.toLocaleString(dateLocale())} caption={t('tactical.analytics.debriefDownloads')} className="hot" />
              <LabelBlock value={Math.round(data.total_duration_seconds / 3600).toLocaleString(dateLocale()) + 'h'} caption={t('tactical.analytics.hoursMedia')} className="dark" />
              <LabelBlock value={fmtBytes(data.total_size_bytes)} caption={t('tactical.analytics.debriefStorage')} className="dark" />
              {data.busiest_day && (
                <div className="ta-debrief-busy"><span className="tx-micro">{t('tactical.analytics.busiest')}</span>
                  <b>{data.busiest_day.day}</b><span>{t('tactical.analytics.downloadsCount', { count: data.busiest_day.count })}</span></div>
              )}
            </div>
            <div className="ta-debrief-months">
              <span className="tx-micro">{t('tactical.analytics.months')}</span>
              <div className="ta-months">
                {t('tactical.analytics.monthNames').split(' ').map((m, i) => {
                  const v = months[i] || 0;
                  const lit = v ? Math.max(1, Math.round((v / maxM) * 10)) : 0;
                  return (
                    <div key={m} className="ta-month" title={t('tactical.analytics.monthTip', { month: m, count: v })}>
                      <span className="ta-month-col">
                        {Array.from({ length: 10 }, (_, k) => <i key={k} className={k < lit ? (v === maxM ? 'peak' : 'on') : ''} style={{ '--k': k, '--i': i }} />)}
                      </span>
                      <span className="ta-month-l">{m}</span>
                    </div>
                  );
                })}
              </div>
            </div>
            {ups.length > 0 && (
              <ol className="ta-targets ta-debrief-ups">
                <li className="head"><span className="tx-micro">{t('tactical.analytics.topChannels')}</span></li>
                {ups.map((u, i) => (
                  <li key={u.uploader}>
                    <span className="num">{pad(i + 1)}</span>
                    <span className="t">{u.uploader}</span>
                    <SegBar value={u.count / maxU} segments={16} className={i === 0 ? 'hot' : ''} />
                    <b>{u.count}</b>
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
        <div className="ta-debrief-foot">
          <button type="button" className="tx-btn sm" onClick={() => setYear(y => y - 1)}>‹ {year - 1}</button>
          {year < thisYear && <button type="button" className="tx-btn sm" onClick={() => setYear(y => y + 1)}>{year + 1} ›</button>}
          <span className="ta-debrief-gap" />
          <button type="button" className="tx-btn go" onClick={onClose}>{t('tactical.analytics.close')}</button>
        </div>
      </div>
    </div>
  );
}
