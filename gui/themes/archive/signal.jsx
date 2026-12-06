// Theme Archive's Signal: TALK 連絡 (gui/themes/archive/DIRECTION.md), laid out like a school game's
// messenger. The quick queries are contacts; the SQL is a conversation (your question, the database's answer
// as a ruled table); the live events are a thread of square-cut messages; webhooks, the schema and the API are
// pinned notes. The logic is useSignalPage (pages/signal-logic.js).
'use strict';

import { HudRing, LabelBlock, Marker, Slant, TickStrip } from './ornaments.jsx';

const pad = (n, w = 2) => String(n).padStart(w, '0');

export function ArchiveSignalView({
  presets, activePreset, pickPreset, sql, editSql, runQuery, running, result, handleExportResult, schemaOpen,
  setSchemaOpen, schemaText, docsOpen, setDocsOpen, webhooksOpen, setWebhooksOpen, eventsOpen, setEventsOpen, baseUrl,
  copyBaseUrl, webhooks, whCompleteUrl, setWhCompleteUrl, whErrorUrl, setWhErrorUrl, whSaving, saveWebhooks,
  removeWebhook, liveEvents, clearLiveEvents,
}) {
  const onKey = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runQuery(); } };
  return (
    <div className="content active ar-page ar-talk">
      {/* CONTACTS: the quick queries */}
      <aside className="ar-contacts" data-tour="signal-presets">
        <div className="ar-sec-head"><LabelBlock n="A" label="QUICK QUERIES" /><HudRing size={40} tone="ink" value={presets.length ? 1 : 0} /></div>
        <ol>
          {presets.map((p, i) => (
            <li key={i}>
              <button type="button" className={'ar-contact' + (activePreset === i ? ' on' : '')} onClick={() => pickPreset(i)}>
                <span className="ar-contact-no">{pad(i + 1)}</span>
                <span className="ar-contact-name">{p.label}</span>
              </button>
            </li>
          ))}
        </ol>
        <p className="ar-micro ar-contacts-note">LOCAL DATA ONLY · ONE SELECT AT A TIME · NOTHING IS CHANGED</p>
      </aside>

      {/* THE CONVERSATION: question → answer */}
      <section className="ar-thread" data-tour="signal-query">
        <div className="ar-sec-head">
          <LabelBlock n="B" label="ASK THE DATABASE" jp="連絡" />
          {result && !result.error && <span className="ar-micro">{result.row_count} ROWS · {result.time_ms} MS</span>}
          {result && !result.error && (
            <button type="button" className="ar-link-btn" onClick={handleExportResult}>EXPORT RESULT</button>
          )}
        </div>
        <div className="ar-msgs">
          <div className="ar-msg me">
            <span className="ar-hud-c tl" aria-hidden="true" /><span className="ar-hud-c br" aria-hidden="true" />
            <span className="ar-msg-who"><Marker kind="tri" tone="ink">you · sql (select only)</Marker><TickStrip count={12} lit={running ? 12 : 0} /></span>
            <textarea className="ar-msg-sql" value={sql} onChange={e => editSql(e.target.value)} onKeyDown={onKey}
              spellCheck={false} aria-label="SQL query" rows={Math.min(12, Math.max(4, sql.split('\n').length + 1))} />
            <div className="ar-msg-foot">
              <span className="ar-micro">CTRL+ENTER SENDS</span>
              <button type="button" className="ar-key accent small" onClick={runQuery} disabled={running}>
                <span className="ar-key-in">{running ? 'EXECUTING…' : 'EXECUTE ›'}</span>
              </button>
            </div>
          </div>
          {result && result.error ? (
            <div className="ar-msg them bad">
              <span className="ar-msg-who">DATABASE · ERROR</span>
              <div className="ar-msg-text">{result.error}</div>
            </div>
          ) : result && result.columns && result.columns.length > 0 ? (
            <div className="ar-msg them">
              <span className="ar-hud-c tl" aria-hidden="true" /><span className="ar-hud-c br" aria-hidden="true" />
              <span className="ar-msg-who"><Marker kind="diamond" tone="accent">database · {result.row_count} rows</Marker><span className="ar-hud-code">{result.time_ms} MS</span></span>
              <div className="ar-msg-table">
                <table className="ar-table">
                  <thead><tr>{result.columns.map(c => <th key={c}>{c.toUpperCase()}</th>)}</tr></thead>
                  <tbody>
                    {result.rows.map((row, i) => (
                      <tr key={i}>
                        {row.map((cell, j) => (
                          <td key={j} className="mono">
                            {cell === null ? <span className="dim">NULL</span> : typeof cell === 'number' ? cell.toLocaleString() : String(cell)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : !running ? (
            <div className="ar-msg them quiet">
              <span className="ar-msg-who">DATABASE</span>
              <div className="ar-msg-text">Pick a quick query on the left, or write one and send it.</div>
            </div>
          ) : null}
        </div>
      </section>

      {/* THE LIVE THREAD + PINNED NOTES */}
      <aside className="ar-side">
        <section className="ar-panel ar-live" data-tour="signal-events">
          <div className="ar-sec-head">
            <HudRing size={44} value={eventsOpen ? 1 : 0} spin={eventsOpen} />
            <LabelBlock n="C" label="LIVE EVENTS" />
            {eventsOpen && <span className="ar-live-on"><i />CONNECTED</span>}
          </div>
          {eventsOpen ? (
            <>
              <ol className="ar-live-list">
                {liveEvents.length === 0
                  ? <li className="ar-empty-line">WAITING FOR EVENTS…</li>
                  : liveEvents.map((ev, i) => (
                    <li key={i} className={'ar-live-msg ' + (ev.status || '')}>
                      <span className="ar-live-ts">{ev.ts}</span>
                      <span className="ar-live-st">{(ev.status || '').toUpperCase()}</span>
                      <span className="ar-live-txt">{ev.title || ev.message || ev.current_item_title || (ev.pct !== undefined ? ev.pct + '%' : '')}</span>
                    </li>
                  ))}
              </ol>
              <div className="ar-live-keys">
                <Slant as="button" type="button" onClick={clearLiveEvents}>CLEAR</Slant>
                <Slant as="button" type="button" onClick={() => setEventsOpen(false)}>DISCONNECT</Slant>
              </div>
            </>
          ) : (
            <div className="ar-live-off">
              <p className="ar-micro">EVERY PROGRESS EVENT THE APP SENDS, AS IT HAPPENS.</p>
              <Slant as="button" type="button" className="key-accent" onClick={() => setEventsOpen(true)}>● CONNECT</Slant>
            </div>
          )}
        </section>

        <Note n="D" label="WEBHOOKS" tour="signal-webhooks" open={webhooksOpen} setOpen={setWebhooksOpen}>
          <p className="ar-micro">POST JSON TO OTHER PROGRAMS ON DOWNLOAD EVENTS</p>
          {[['complete', whCompleteUrl, setWhCompleteUrl], ['error', whErrorUrl, setWhErrorUrl]].map(([evt, val, setVal]) => (
            <div key={evt} className="ar-hook">
              <span className="ar-row-label">ON {evt.toUpperCase()}</span>
              {(webhooks[evt] || []).map(url => (
                <div key={url} className="ar-hook-url">
                  <span title={url}>{url}</span>
                  <button type="button" className="ar-link-btn danger" title="Remove" onClick={() => removeWebhook(evt, url)}>✕</button>
                </div>
              ))}
              <input className="ar-field-input" value={val} onChange={e => setVal(e.target.value)} placeholder="https://hooks.example.com/..." />
            </div>
          ))}
          <Slant as="button" type="button" on onClick={saveWebhooks} disabled={whSaving}>{whSaving ? 'SAVING…' : 'SAVE WEBHOOKS'}</Slant>
        </Note>

        <Note n="E" label="SCHEMA" tour="signal-schema" open={schemaOpen} setOpen={setSchemaOpen}>
          <pre className="ar-schema">{schemaText}</pre>
        </Note>

        <Note n="F" label="LOCAL API" tour="signal-api" open={docsOpen} setOpen={setDocsOpen}>
          <p className="ar-note-text">
            For programs on this computer. Every request sends <b>Authorization: Bearer &lt;key&gt;</b>; make a key, and
            choose what it may do, in Config → API ACCESS.
          </p>
          <ol className="ar-api">
            {[
              ['GET', '/api/v1/status', 'any key', 'App and yt-dlp versions, queued and active downloads'],
              ['POST', '/api/v1/downloads', 'downloads:create', 'Queue a download {url, mode?, quality?, container?, audio_format?, audio_quality?}'],
              ['GET', '/api/v1/queue', 'queue:read', 'The queue: each job\'s link, label and status'],
              ['GET', '/api/v1/events', 'events:read', 'Progress as server-sent events (text/event-stream)'],
            ].map(([method, path, scope, desc]) => (
              <li key={path}>
                <span className={'ar-api-m ' + method.toLowerCase()}>{method}</span>
                <b>{path}</b>
                <span className="ar-micro">{scope}</span>
                <span className="ar-api-d">{desc}</span>
              </li>
            ))}
          </ol>
          <p className="ar-note-text dim">Downloads go to the download folder with your Config defaults. Settings, files, history and backups are for MellowDLP's own window only.</p>
          <div className="ar-api-base">
            <span className="ar-micro">BASE URL</span><b>{baseUrl}</b>
            <Slant as="button" type="button" onClick={copyBaseUrl}>COPY</Slant>
          </div>
        </Note>
      </aside>
    </div>
  );
}

// A pinned note that folds open
function Note({ n, label, tour, open, setOpen, children }) {
  return (
    <section className={'ar-note' + (open ? ' open' : '')} data-tour={tour}>
      <button type="button" className="ar-note-head" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <span className="ar-note-n">{n}</span><span className="ar-note-label">{label}</span><span className="ar-note-sign">{open ? '−' : '+'}</span>
      </button>
      {open && <div className="ar-note-body">{children}</div>}
    </section>
  );
}
