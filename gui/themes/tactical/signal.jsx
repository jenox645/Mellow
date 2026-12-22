// Theme Tactical's Signal: COMMS, a radio operator's station (gui/themes/tactical/DIRECTION.md). The quick
// queries are memory channels (each says what it reads: its table and its row limit); the SQL terminal
// transmits (a line-numbered editor) and receives (the answer as a ruled table, numbers with a bar to the
// column's largest); the live event stream is the link log; webhooks are relays; the schema the codebook
// and the local API the protocol, as drawers. The logic is useSignalPage (pages/signal-logic.js).
'use strict';

import { Brackets, Caption, Hatch, LabelBlock, Node, Reg, SegBar } from './ornaments.jsx';
import { dateLocale, t, tp } from '../../lib/i18n.js';
import { fmtPct } from '../../lib/util.js';
import { PageHead } from './feed.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');

// What a channel reads, from its own SQL: its main table (subqueries and EXTRACT(… FROM …) left out) and
// its row limit
function channelInfo(sql) {
  let top = sql.replace(/--[^\n]*/g, '');
  while (/\([^()]*\)/.test(top)) top = top.replace(/\([^()]*\)/g, '');
  const from = /\bFROM\s+([a-z_]+)/i.exec(top);
  const limit = /\bLIMIT\s+(\d+)/i.exec(sql);
  const table = from ? from[1] : t('tactical.signal.query');
  return limit ? t('tactical.signal.rowsMax', { table, count: limit[1] }) : t('tactical.signal.rowsAll', { table });
}

export function TacticalSignalView({
  presets, activePreset, pickPreset, sql, editSql, runQuery, running, result, handleExportResult, schemaOpen,
  setSchemaOpen, schemaText, docsOpen, setDocsOpen, webhooksOpen, setWebhooksOpen, eventsOpen, setEventsOpen, baseUrl,
  copyBaseUrl, webhooks, whCompleteUrl, setWhCompleteUrl, whErrorUrl, setWhErrorUrl, whSaving, saveWebhooks,
  removeWebhook, liveEvents, clearLiveEvents,
}) {
  const onKey = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runQuery(); } };
  const lines = sql.split('\n');
  const relays = (webhooks.complete || []).length + (webhooks.error || []).length;

  return (
    <div className="content active">
      <div className="tx-page ts">
        <PageHead num="05" kicker="SECTION 05 // SIGNAL" title={t('tactical.signal.title')} jp="通信">
          <span className={'ts-carrier' + (eventsOpen ? ' on' : '')}><Node kind="dot" size={9} />{eventsOpen ? t('tactical.signal.carrier') : t('tactical.signal.noCarrier')}</span>
          <Reg />
          <span className="tx-micro">{t('tactical.signal.relaysCount', { count: relays })}</span>
        </PageHead>

        <div className="ts-grid">
          {/* CHANNELS: the quick queries */}
          <section className="tx-block ts-channels" data-tour="signal-presets">
            <Caption num="A" title={t('tactical.signal.channels')} jp="周波数" />
            <ol>
              {presets.map((p, i) => (
                <li key={i}>
                  <button type="button" className={'ts-ch' + (activePreset === i ? ' on' : '')} aria-pressed={activePreset === i} onClick={() => pickPreset(i)}>
                    <span className="ts-ch-n">CH{pad(i + 1)}</span>
                    <span className="ts-ch-name">{p.label}</span>
                    <span className="ts-ch-info">{channelInfo(p.sql)}</span>
                  </button>
                </li>
              ))}
            </ol>
            <p className="ts-note"><Reg size={8} />{t('tactical.signal.localOnly')}</p>
          </section>

          {/* TRANSMIT / RECEIVE: the SQL terminal */}
          <section className="ts-console" data-tour="signal-query">
            <div className="tx-block ts-tx tx-bracketed">
              <Brackets />
              <Caption num="B" title={t('tactical.signal.transmit')} jp="送信">
                <span className="tx-micro">{t('tactical.signal.selectOnly', { source: activePreset >= 0 ? 'CH' + pad(activePreset + 1) : t('tactical.signal.ownQuery') })}</span>
              </Caption>
              <div className="ts-editor">
                <div className="ts-gutter" aria-hidden="true">{lines.map((_, i) => <span key={i}>{pad(i + 1)}</span>)}</div>
                <textarea className="ts-sql" value={sql} onChange={e => editSql(e.target.value)} onKeyDown={onKey}
                  spellCheck={false} aria-label={t('tactical.signal.sqlLabel')} rows={Math.min(14, Math.max(5, lines.length + 1))} />
              </div>
              <div className="ts-tx-foot">
                <SegBar value={running ? 1 : 0} segments={28} className={'ts-tx-meter' + (running ? ' hot run' : '')} />
                <span className="tx-micro">CTRL+ENTER</span>
                <button type="button" className="tx-btn go" onClick={runQuery} disabled={running}>{running ? t('tactical.signal.transmitting') : t('tactical.signal.transmitGo')}</button>
              </div>
            </div>

            <div className="tx-block ts-rx">
              <Caption num="C" title={t('tactical.signal.receive')} jp="受信">
                {result && !result.error && <span className="tx-micro">{t('tactical.signal.rows', { count: result.row_count, ms: result.time_ms })}</span>}
                {result && !result.error && (
                  <span className="tx-menu"><button type="button" onClick={handleExportResult}>{t('tactical.signal.export')}</button></span>
                )}
              </Caption>
              {result && result.error ? (
                <div className="ts-rx-err"><Hatch className="err">{t('tactical.signal.error')}</Hatch><span>{result.error}</span></div>
              ) : result && result.columns && result.columns.length > 0 ? (
                <Answer result={result} />
              ) : running ? (
                <div className="ts-empty"><Reg size={9} />{t('tactical.signal.awaiting')}</div>
              ) : (
                <div className="ts-empty"><Reg size={9} />{t('tactical.signal.nothingYet')}</div>
              )}
            </div>
          </section>

          {/* LINK, RELAYS, CODEBOOK, PROTOCOL */}
          <div className="ts-side">
            <section className={'tx-block ts-link' + (eventsOpen ? ' on' : '')} data-tour="signal-events">
              <Caption num="D" title={t('tactical.signal.link')} jp="回線">
                {eventsOpen && <span className="tx-micro">{t('tactical.signal.events', { count: liveEvents.length })}</span>}
              </Caption>
              {eventsOpen ? (
                <>
                  <ol className="ts-log">
                    {liveEvents.length === 0
                      ? <li className="ts-empty"><Reg size={9} />{t('tactical.signal.listening')}</li>
                      : liveEvents.map((ev, i) => (
                        <li key={i} className={'ts-ev ' + (ev.status || '')}>
                          <span className="ts-ev-ts">{ev.ts}</span>
                          <span className="ts-ev-st">{(ev.status || '').toUpperCase()}</span>
                          <span className="ts-ev-txt">{ev.title || ev.message || ev.current_item_title || (ev.pct !== undefined ? fmtPct(ev.pct) : '')}</span>
                        </li>
                      ))}
                  </ol>
                  <div className="ts-link-keys">
                    <button type="button" className="tx-btn sm" onClick={clearLiveEvents}>{t('tactical.signal.clear')}</button>
                    <button type="button" className="tx-btn sm danger" onClick={() => setEventsOpen(false)}>{t('tactical.signal.disconnect')}</button>
                  </div>
                </>
              ) : (
                <div className="ts-link-off">
                  <svg className="ts-scope" viewBox="0 0 240 44" preserveAspectRatio="none" aria-hidden="true">
                    {[60, 120, 180].map(x => <line key={x} x1={x} x2={x} y1="0" y2="44" />)}
                    <line className="flat" x1="0" x2="240" y1="22" y2="22" />
                  </svg>
                  <p className="ts-note">{t('tactical.signal.linkNote')}</p>
                  <button type="button" className="tx-btn go" onClick={() => setEventsOpen(true)}>{t('tactical.signal.connect')}</button>
                </div>
              )}
            </section>

            <Drawer num="E" title={t('tactical.signal.relays')} jp="中継" tour="signal-webhooks" open={webhooksOpen} setOpen={setWebhooksOpen}
              side={<span className="tx-micro">{t('tactical.signal.relaysSet', { count: relays })}</span>}>
              <p className="ts-note">{t('tactical.signal.relaysNote')}</p>
              {[['complete', whCompleteUrl, setWhCompleteUrl], ['error', whErrorUrl, setWhErrorUrl]].map(([evt, val, setVal]) => (
                <div key={evt} className="ts-relay">
                  <span className={'ts-relay-on ' + evt}>{t(evt === 'error' ? 'tactical.signal.onError' : 'tactical.signal.onComplete')}</span>
                  {(webhooks[evt] || []).map(url => (
                    <div key={url} className="ts-relay-url">
                      <Node kind="diamond" size={7} filled className={evt === 'error' ? 'bad' : 'hot'} />
                      <span title={url}>{url}</span>
                      <button type="button" className="ts-x" title={t('tactical.signal.remove')} aria-label={t('tactical.signal.removeUrl', { url })} onClick={() => removeWebhook(evt, url)}>✕</button>
                    </div>
                  ))}
                  <input className="ts-input" value={val} onChange={e => setVal(e.target.value)} placeholder="https://hooks.example.com/…" aria-label={t('signal.webhooks.' + evt)} />
                </div>
              ))}
              <button type="button" className="tx-btn on" onClick={saveWebhooks} disabled={whSaving}>{whSaving ? t('tactical.signal.saving') : t('tactical.signal.saveRelays')}</button>
            </Drawer>

            <Drawer num="F" title={t('tactical.signal.codebook')} jp="符号表" tour="signal-schema" open={schemaOpen} setOpen={setSchemaOpen}
              side={<span className="tx-micro">{t('tactical.signal.tables')}</span>}>
              <pre className="ts-schema">{schemaText}</pre>
            </Drawer>

            <Drawer num="G" title={t('tactical.signal.protocol')} jp="規約" tour="signal-api" open={docsOpen} setOpen={setDocsOpen}
              side={<span className="tx-micro">/API/V1</span>}>
              <p className="ts-text">
                {tp('signal.api.intro', { header: <b key="header">{'Authorization: Bearer <' + t('signal.api.key') + '>'}</b> })}
              </p>
              <ol className="ts-api">
                {[
                  ['GET', '/api/v1/status', t('signal.api.anyKey'), t('signal.api.status')],
                  ['POST', '/api/v1/downloads', 'downloads:create', t('signal.api.downloads')],
                  ['GET', '/api/v1/queue', 'queue:read', t('signal.api.queue')],
                  ['GET', '/api/v1/events', 'events:read', t('signal.api.events')],
                ].map(([method, path, scope, desc]) => (
                  <li key={path}>
                    <span className={'ts-m ' + method.toLowerCase()}>{method}</span>
                    <b>{path}</b>
                    <span className="tx-micro">{scope}</span>
                    <span className="ts-api-d">{desc}</span>
                  </li>
                ))}
              </ol>
              <p className="ts-text dim">{t('signal.api.where')}</p>
              <div className="ts-base">
                <LabelBlock value="BASE" caption="URL" className="dark sm" />
                <b>{baseUrl}</b>
                <button type="button" className="tx-btn sm" onClick={copyBaseUrl}>{t('tactical.signal.copy')}</button>
              </div>
            </Drawer>
          </div>
        </div>
      </div>
    </div>
  );
}

// The answer as a ruled table: a column of numbers gets a bar under each value, scaled to its largest
function Answer({ result }) {
  const maxes = result.columns.map((_, j) => {
    const vals = result.rows.map(r => r[j]).filter(v => v !== null && v !== undefined);
    return vals.length && vals.every(v => typeof v === 'number') ? Math.max(...vals.map(Math.abs), 0) : null;
  });
  return (
    <div className="ts-answer">
      <table className="ta-table ts-table">
        <thead><tr>{result.columns.map((c, j) => <th key={c} className={maxes[j] != null ? 'r' : ''}>{c.toUpperCase()}</th>)}</tr></thead>
        <tbody>
          {result.rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => (
                <td key={j} className={'mono' + (maxes[j] != null ? ' r' : '')}>
                  {cell === null ? <span className="dim">NULL</span>
                    : maxes[j] != null ? (
                      <span className="ts-num">
                        {cell.toLocaleString(dateLocale())}
                        <i style={{ transform: `scaleX(${maxes[j] ? Math.abs(cell) / maxes[j] : 0})` }} aria-hidden="true" />
                      </span>
                    ) : String(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// A section that folds open: its caption is the toggle
function Drawer({ num, title, jp, tour, open, setOpen, side, children }) {
  return (
    <section className={'tx-block ts-drawer' + (open ? ' open' : '')} data-tour={tour}>
      <button type="button" className="ts-drawer-head" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <Caption num={num} title={title} jp={jp}>{side}<span className="ts-drawer-sign" aria-hidden="true">{open ? '−' : '+'}</span></Caption>
      </button>
      {open && <div className="ts-drawer-body">{children}</div>}
    </section>
  );
}
