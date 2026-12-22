// SIGNAL API page — SQL terminal, schema/API reference, webhooks, live events.
// The logic is useSignalPage (signal-logic.js); this file is Classic's view of it. A theme can
// register its own view of the page (gui/themes/slots.jsx, `pages: { signal: … }`).
'use strict';

import { SVG } from '../components/icons.jsx';
import { Mascot } from '../components/common.jsx';
import {
  MASCOT_FRUSTRATED, MASCOT_TROUBLESHOOTING_SAFE, MASCOT_VIBING,
} from '../lib/mascots.js';
import { useSignalPage } from './signal-logic.js';
import { t, tp, dateLocale } from '../lib/i18n.js';
import { fmtPct } from '../lib/util.js';

// Words that are code in every language: SQL's NULL, an example address
const SQL_NULL = 'NULL';
const WEBHOOK_EXAMPLE = 'https://hooks.example.com/...';
// API REFERENCE: each /api/v1 endpoint, the key scope it needs (null: any key) and its line (signal.api.<id>)
const API_ROWS = [
  ['GET', '/api/v1/status', null, 'status'],
  ['POST', '/api/v1/downloads', 'downloads:create', 'downloads'],
  ['GET', '/api/v1/queue', 'queue:read', 'queue'],
  ['GET', '/api/v1/events', 'events:read', 'events'],
];

// The Signal API page: its logic, drawn by the theme's view (Classic's unless the theme has one)
export function SignalApiPage({ View = ClassicSignalView, ...props }) {
  const signal = useSignalPage(props);
  return <View {...signal} />;
}

export function ClassicSignalView({
  presets, activePreset, pickPreset, sql, editSql, runQuery, running, result, handleExportResult, schemaOpen,
  setSchemaOpen, schemaText, docsOpen, setDocsOpen, webhooksOpen, setWebhooksOpen, eventsOpen, setEventsOpen, baseUrl,
  copyBaseUrl, webhooks, whCompleteUrl, setWhCompleteUrl, whErrorUrl, setWhErrorUrl, whSaving, saveWebhooks,
  removeWebhook, liveEvents, clearLiveEvents,
}) {
  const liveEventsRef = React.useRef(null);

  return (
    <div className="content active">
      <div className="vhead">
        <div>
          <div className="vlabel">{'APIシグナル / ' + t('signal.label')}</div>
          <div className="vtitle"><span style={{ color: 'var(--t1)' }}>{t('signal.title')}</span> <span className="a">{t('signal.titleAccent')}</span></div>
        </div>
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)', textAlign: 'right' }}>
          {t('signal.terminal')}<br />
          <span style={{ color: 'var(--accent-2)' }}>{t('signal.localOnly')}</span>
        </div>
      </div>

      <div className="terminal-layout">
        {/* PRESET LIST */}
        <div className="preset-panel" data-tour="signal-presets">
          <div className="ph">
            <span className="ptag amber">{t('signal.presetsTag')}</span>
            <span className="ptitle">{t('signal.quickQueries')}</span>
          </div>
          {presets.map((p, i) => (
            <div
              key={i}
              className={'preset-item' + (activePreset === i ? ' active' : '')}
              onClick={() => pickPreset(i)}
            >
              {p.label}
            </div>
          ))}
        </div>

        {/* QUERY PANEL */}
        <div className="query-panel" data-tour="signal-query">
          <div className="query-area">
            <div className="inp-label" style={{ marginBottom: 6 }}>{t('signal.sqlLabel')}</div>
            <textarea
              className="query-textarea"
              value={sql}
              onChange={e => editSql(e.target.value)}
              spellCheck={false}
            />
          </div>
          <div className="query-footer">
            <button className="btn btn-primary btn-sm" onClick={runQuery} disabled={running}>
              {running ? t('signal.executing') : t('signal.execute')}
            </button>
            {result && !result.error && (
              <>
                <div className="query-time">
                  {tp('signal.rows', { count: result.row_count, ms: result.time_ms })}
                </div>
                <button className="btn btn-secondary btn-sm" style={{ marginLeft: 'auto' }} onClick={handleExportResult}>
                  {t('signal.export')}
                </button>
              </>
            )}
          </div>

          <div className="results-area">
            {result && result.error ? (
              <div className="error-state">
                <img src={MASCOT_FRUSTRATED} className="error-mascot" alt="" />
                <div className="error-msg">{result.error}</div>
              </div>
            ) : result && result.columns && result.columns.length > 0 ? (
              <table className="data-table" style={{ minWidth: '100%' }}>
                <thead>
                  <tr>{result.columns.map(c => <th key={c}>{c.toUpperCase()}</th>)}</tr>
                </thead>
                <tbody>
                  {result.rows.map((row, i) => (
                    <tr key={i}>
                      {row.map((cell, j) => (
                        <td key={j} className="mono">
                          {cell === null ? <span style={{ color: 'var(--t4)' }}>{SQL_NULL}</span>
                            : typeof cell === 'number' ? cell.toLocaleString(dateLocale())
                            : String(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : !running ? (
              <div className="error-state">
                <Mascot src={MASCOT_TROUBLESHOOTING_SAFE || MASCOT_VIBING} className="error-mascot" wrapClass="error-mascot" style={{ width: 80 }} />
                <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t3)', textAlign: 'center' }}>
                  {t('signal.empty')}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {/* SCHEMA */}
      <div data-tour="signal-schema" style={{ marginTop: 16 }}>
        <div className="opts-adv-toggle" style={{ padding: '10px 0', borderTop: '1px solid var(--border)' }}
          onClick={() => setSchemaOpen(o => !o)}>
          <span dangerouslySetInnerHTML={{ __html: schemaOpen ? SVG.chevron_down : SVG.chevron_right }} />
          {t('signal.schema')}
        </div>
        {schemaOpen && <div className="schema-block">{schemaText}</div>}
      </div>

      {/* REST API DOCS */}
      <div data-tour="signal-api" style={{ marginTop: 4 }}>
        <div className="opts-adv-toggle" style={{ padding: '10px 0', borderTop: '1px solid var(--border)' }}
          onClick={() => setDocsOpen(o => !o)}>
          <span dangerouslySetInnerHTML={{ __html: docsOpen ? SVG.chevron_down : SVG.chevron_right }} />
          {t('signal.api.title')}
        </div>
        {docsOpen && (
          <div className="schema-block" style={{ fontSize: 11, lineHeight: 1.8 }}>
            <div style={{ color: 'var(--t3)', marginBottom: 6 }}>
              {tp('signal.api.intro', { header: <span key="header" style={{ color: 'var(--t1)' }}>{'Authorization: Bearer <' + t('signal.api.key') + '>'}</span> })}
            </div>
            {API_ROWS.map(([method, path, scope, line]) => (
              <div key={path} style={{ display: 'flex', gap: 8, padding: '2px 0' }}>
                <span style={{ color: method === 'GET' ? 'var(--accent)' : 'var(--accent-2)', minWidth: 36 }}>{method}</span>
                <span style={{ color: 'var(--t1)', minWidth: 150 }}>{path}</span>
                <span style={{ color: 'var(--accent-3)', minWidth: 110 }}>{scope || t('signal.api.anyKey')}</span>
                <span style={{ color: 'var(--t4)' }}>{t('signal.api.' + line)}</span>
              </div>
            ))}
            <div style={{ marginTop: 6, color: 'var(--t4)' }}>
              {t('signal.api.where')}
            </div>
            <div style={{ marginTop: 8, color: 'var(--t3)' }}>
              {t('signal.api.baseUrl') + ' '}<span style={{ color: 'var(--accent)' }}>{baseUrl}</span>
              <button className="btn btn-secondary btn-sm" style={{ marginLeft: 12 }}
                onClick={copyBaseUrl}>
                {t('signal.api.copy')}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* OUTBOUND WEBHOOKS */}
      <div data-tour="signal-webhooks" style={{ marginTop: 4 }}>
        <div className="opts-adv-toggle" style={{ padding: '10px 0', borderTop: '1px solid var(--border)' }}
          onClick={() => setWebhooksOpen(o => !o)}>
          <span dangerouslySetInnerHTML={{ __html: webhooksOpen ? SVG.chevron_down : SVG.chevron_right }} />
          {t('signal.webhooks.title')}
        </div>
        {webhooksOpen && (
          <div style={{ padding: '8px 0', fontFamily: 'var(--font-mono)', fontSize: 11 }}>
            <div style={{ color: 'var(--t4)', marginBottom: 8 }}>{t('signal.webhooks.sub')}</div>
            {[['complete', whCompleteUrl, setWhCompleteUrl], ['error', whErrorUrl, setWhErrorUrl]].map(([evt, val, setVal]) => (
              <div key={evt} style={{ marginBottom: 12 }}>
                <div style={{ color: 'var(--t3)', marginBottom: 4 }}>{tp('signal.webhooks.on', { event: t('signal.webhooks.' + evt) })}</div>
                {(webhooks[evt] || []).map(url => (
                  <div key={url} style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 4 }}>
                    <span style={{ flex: 1, color: 'var(--accent)', overflow: 'hidden', textOverflow: 'ellipsis' }}>{url}</span>
                    <span style={{ cursor: 'pointer', color: 'var(--danger)' }} onClick={() => removeWebhook(evt, url)}>✕</span>
                  </div>
                ))}
                <div style={{ display: 'flex', gap: 6 }}>
                  <input className="form-input" style={{ flex: 1 }} value={val}
                    onChange={e => setVal(e.target.value)} placeholder={WEBHOOK_EXAMPLE} />
                </div>
              </div>
            ))}
            <button className="btn btn-primary btn-sm" onClick={saveWebhooks} disabled={whSaving}>
              {whSaving ? t('signal.webhooks.saving') : t('signal.webhooks.save')}
            </button>
          </div>
        )}
      </div>

      {/* LIVE EVENT STREAM */}
      <div data-tour="signal-events" style={{ marginTop: 4 }}>
        <div className="opts-adv-toggle" style={{ padding: '10px 0', borderTop: '1px solid var(--border)' }}
          onClick={() => setEventsOpen(o => !o)}>
          <span dangerouslySetInnerHTML={{ __html: eventsOpen ? SVG.chevron_down : SVG.chevron_right }} />
          {t('signal.events.title') + ' '}{eventsOpen && <span style={{ color: 'var(--accent)', fontSize: 10.5, marginLeft: 8 }}>{t('signal.events.connected')}</span>}
        </div>
        {eventsOpen && (
          <div style={{ background: 'var(--bg2)', border: '1px solid var(--border)', padding: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 4 }}>
              <button className="btn btn-secondary btn-sm" onClick={clearLiveEvents}>{t('signal.events.clear')}</button>
            </div>
            <div ref={liveEventsRef} style={{ maxHeight: 220, overflow: 'auto', fontFamily: 'var(--font-mono)', fontSize: 10.5 }}>
              {liveEvents.length === 0
                ? <div style={{ color: 'var(--t4)', textAlign: 'center', padding: 12 }}>{t('signal.events.waiting')}</div>
                : liveEvents.map((ev, i) => (
                  <div key={i} style={{ display: 'flex', gap: 10, padding: '2px 0', borderBottom: '1px solid var(--border)' }}>
                    <span style={{ color: 'var(--t4)', flexShrink: 0 }}>{ev.ts}</span>
                    <span style={{ color: 'var(--accent-2)', flexShrink: 0, minWidth: 80 }}>{ev.status}</span>
                    <span style={{ color: 'var(--t2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {ev.title || ev.message || ev.current_item_title || (ev.pct !== undefined ? fmtPct(ev.pct) : '')}
                    </span>
                  </div>
                ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
