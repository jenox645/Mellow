// Theme Studio's Signal: the CONSOLE (gui/themes/studio/DIRECTION.md), set as a document. The quick queries
// are a numbered list of recipes; the query is set in mono on its own sheet with the answer as a table under
// it; the live events run down a log column beside, with webhooks, the schema and the local API as notes.
// The logic is useSignalPage (pages/signal-logic.js).
'use strict';

import { Dot, SectionHead } from './ornaments.jsx';

export function StudioSignalView({
  presets, activePreset, pickPreset, sql, editSql, runQuery, running, result, handleExportResult, schemaOpen,
  setSchemaOpen, schemaText, docsOpen, setDocsOpen, webhooksOpen, setWebhooksOpen, eventsOpen, setEventsOpen, baseUrl,
  copyBaseUrl, webhooks, whCompleteUrl, setWhCompleteUrl, whErrorUrl, setWhErrorUrl, whSaving, saveWebhooks,
  removeWebhook, liveEvents, clearLiveEvents,
}) {
  const onKey = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runQuery(); } };
  return (
    <div className="content active st-page st-console">
      <div className="st-console-main">
        <section data-tour="signal-presets">
          <SectionHead n="1" title="Recipes" aside="quick queries" />
          <ol className="st-recipes">
            {presets.map((p, i) => (
              <li key={i}>
                <button type="button" className={'st-recipe' + (activePreset === i ? ' on' : '')} onClick={() => pickPreset(i)}>
                  <b>{i + 1}</b>{activePreset === i && <Dot />}{p.label}
                </button>
              </li>
            ))}
          </ol>
        </section>
        <section className="st-query" data-tour="signal-query">
          <SectionHead n="2" title="Query" aside="one SELECT · local data · nothing is changed" />
          <textarea className="st-sql" value={sql} onChange={e => editSql(e.target.value)} onKeyDown={onKey} spellCheck={false}
            aria-label="SQL query" rows={Math.min(14, Math.max(5, sql.split('\n').length + 1))} />
          <div className="st-query-foot">
            <span className="st-hint">Ctrl+Enter runs it</span>
            {result && !result.error && <span className="st-hint">{result.row_count} rows · {result.time_ms} ms</span>}
            {result && !result.error && <button type="button" className="st-text-btn" onClick={handleExportResult}>Export the result</button>}
            <button type="button" className="st-btn ink" onClick={runQuery} disabled={running}>{running ? 'Running…' : 'Run ↵'}</button>
          </div>
          {result && result.error ? (
            <p className="st-note bad">{result.error}</p>
          ) : result && result.columns && result.columns.length > 0 ? (
            <div className="st-result">
              <table className="st-table">
                <thead><tr>{result.columns.map(c => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>
                  {result.rows.map((row, i) => (
                    <tr key={i}>{row.map((cell, j) => (
                      <td key={j} className={typeof cell === 'number' ? 'num' : ''}>
                        {cell === null ? <span className="dim">null</span> : typeof cell === 'number' ? cell.toLocaleString() : String(cell)}
                      </td>
                    ))}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : !running ? <p className="st-note">Pick a recipe, or write a query and run it.</p> : null}
        </section>
      </div>

      <aside className="st-console-side">
        <section className="st-log" data-tour="signal-events">
          <SectionHead n="3" title="Live log" aside={eventsOpen ? <span className="st-on"><Dot /> connected</span> : 'off'} />
          {eventsOpen ? (
            <>
              <ol className="st-log-list">
                {liveEvents.length === 0 ? <li className="st-note">Waiting for events…</li> : liveEvents.map((ev, i) => (
                  <li key={i} className={ev.status || ''}>
                    <span className="st-log-ts">{ev.ts}</span>
                    <span className="st-log-st">{ev.status}</span>
                    <span className="st-log-tx">{ev.title || ev.message || ev.current_item_title || (ev.pct !== undefined ? ev.pct + '%' : '')}</span>
                  </li>
                ))}
              </ol>
              <div className="st-log-keys">
                <button type="button" className="st-text-btn" onClick={clearLiveEvents}>Clear</button>
                <button type="button" className="st-text-btn" onClick={() => setEventsOpen(false)}>Disconnect</button>
              </div>
            </>
          ) : (
            <p className="st-note">Every progress event the app sends, as it happens. <button type="button" className="st-text-btn" onClick={() => setEventsOpen(true)}>Connect</button></p>
          )}
        </section>
        <Note n="4" title="Webhooks" tour="signal-webhooks" open={webhooksOpen} setOpen={setWebhooksOpen}>
          <p className="st-note">POST JSON to other programs on download events.</p>
          {[['complete', whCompleteUrl, setWhCompleteUrl], ['error', whErrorUrl, setWhErrorUrl]].map(([evt, val, setVal]) => (
            <div key={evt} className="st-hook">
              <span className="st-choice-l">On {evt}</span>
              {(webhooks[evt] || []).map(url => (
                <div key={url} className="st-hook-url"><span title={url}>{url}</span><button type="button" className="st-x" title="Remove" onClick={() => removeWebhook(evt, url)}>×</button></div>
              ))}
              <input className="st-field" value={val} onChange={e => setVal(e.target.value)} placeholder="https://hooks.example.com/..." />
            </div>
          ))}
          <button type="button" className="st-btn" onClick={saveWebhooks} disabled={whSaving}>{whSaving ? 'Saving…' : 'Save webhooks'}</button>
        </Note>
        <Note n="5" title="Schema" tour="signal-schema" open={schemaOpen} setOpen={setSchemaOpen}>
          <pre className="st-schema">{schemaText}</pre>
        </Note>
        <Note n="6" title="Local API" tour="signal-api" open={docsOpen} setOpen={setDocsOpen}>
          <p className="st-note">For programs on this computer. Every request sends <b>Authorization: Bearer &lt;key&gt;</b>; make a key, and choose what it may do, in Config → API ACCESS.</p>
          <dl className="st-api">
            {[
              ['GET', '/api/v1/status', 'any key', 'App and yt-dlp versions, queued and active downloads'],
              ['POST', '/api/v1/downloads', 'downloads:create', 'Queue a download {url, mode?, quality?, container?, audio_format?, audio_quality?}'],
              ['GET', '/api/v1/queue', 'queue:read', 'The queue: each job\'s link, label and status'],
              ['GET', '/api/v1/events', 'events:read', 'Progress as server-sent events (text/event-stream)'],
            ].map(([m, path, scope, desc]) => (
              <div key={path}><dt><b>{m}</b> {path}</dt><dd>{desc} <em>{scope}</em></dd></div>
            ))}
          </dl>
          <p className="st-note">Downloads go to the download folder with your Config defaults. Settings, files, history and backups are for MellowDLP's own window only.</p>
          <p className="st-note">Base URL <b className="mono">{baseUrl}</b> <button type="button" className="st-text-btn" onClick={copyBaseUrl}>Copy</button></p>
        </Note>
      </aside>
    </div>
  );
}

function Note({ n, title, tour, open, setOpen, children }) {
  return (
    <section className={'st-note-sec' + (open ? ' open' : '')} data-tour={tour}>
      <button type="button" className="st-fold" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <span>{n} · {title}</span><i aria-hidden="true">{open ? '−' : '+'}</i>
      </button>
      {open && <div className="st-note-body">{children}</div>}
    </section>
  );
}
