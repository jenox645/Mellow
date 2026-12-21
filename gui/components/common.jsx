// Small shared components: toggles, mascot renderer, modals, toasts, charts.
'use strict';

import { API } from '../lib/api.js';
import { togglesFor } from '../lib/formats.js';
import { cssVar, matchFolders, splitFolder, stepHistory, themeRgba } from '../lib/util.js';
import { Ico } from './icons.jsx';
import { MENU_EDGE_PX } from '../lib/constants.js';
import { t, tp } from '../lib/i18n.js';

// A fixed-position pop-up menu opened next to what was clicked would run out
// of the window for a card in the last column or row: shift it back inside.
// `ref` goes on the menu; `key` is anything that changes when it reopens.
export function useFitInWindow(key) {
  const ref = React.useRef(null);
  React.useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.transform = '';
    const r = el.getBoundingClientRect();
    const dx = Math.min(0, window.innerWidth - MENU_EDGE_PX - r.right);
    const dy = Math.min(0, window.innerHeight - MENU_EDGE_PX - r.bottom);
    if (dx || dy) el.style.transform = `translate(${Math.max(dx, MENU_EDGE_PX - r.left)}px, ${Math.max(dy, MENU_EDGE_PX - r.top)}px)`;
  }, [key]);
  return ref;
}

export function Toggle({ checked, onChange }) {
  return (
    <div
      className={'toggle' + (checked ? ' on' : '')}
      onClick={() => onChange(!checked)}
    />
  );
}

// The on/off download options for a video or audio download (FORMAT_TOGGLES).
// `values` is {key: bool}; `hints` overrides a toggle's tooltip.
export function FormatToggles({ values, onChange, media, hints }) {
  return (
    <div className="opts-toggles">
      {togglesFor(media).map(opt => (
        <label key={opt.key} className="opts-toggle-item" title={(hints && hints[opt.key]) || (opt.hint ? t('formats.hints.' + opt.key) : undefined)}>
          <input type="checkbox" checked={!!values[opt.key]} onChange={e => onChange(opt.key, e.target.checked)} />
          {t('formats.toggles.' + opt.key)}
        </label>
      ))}
    </div>
  );
}

// OPEN / FOLDER links for a downloaded file (finished-item rows)
export function FileActions({ path }) {
  if (!path) return null;
  const open = (e) => { e.stopPropagation(); API.post('/api/vault/open-file', { path }).catch(() => {}); };
  const folder = (e) => { e.stopPropagation(); API.post('/api/open-folder', { path }).catch(() => {}); };
  return (
    <span className="file-actions" title={path}>
      <span className="info-prev-link" onClick={open}>{t('files.open')}</span>
      <span className="info-prev-link" onClick={folder}>{t('files.folder')}</span>
    </span>
  );
}

export function Mascot({ src, className, style, wrapClass }) {
  if (src && typeof src === 'string') {
    const t = src.trimStart();
    if (t.startsWith('<svg') || t.startsWith('<?xml')) {
      const svgHtml = t.startsWith('<?xml') ? src.replace(/^<\?xml[^?]*\?>\s*/i, '') : src;
      return (
        <div
          className={'mascot-wrap ' + (wrapClass || className || '')}
          style={style}
          dangerouslySetInnerHTML={{ __html: svgHtml }}
        />
      );
    }
  }
  return <img src={src} className={className || 'mascot-img'} style={style} alt="" />;
}

export function EditableStat({ value, colorClass, format, onSave }) {
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState('');
  const inputRef = React.useRef(null);

  const startEdit = () => {
    setDraft(String(value));
    setEditing(true);
  };

  React.useEffect(() => {
    if (editing && inputRef.current) inputRef.current.select();
  }, [editing]);

  const commit = () => {
    setEditing(false);
    if (onSave && draft !== String(value)) onSave(draft);
  };

  if (editing) {
    return (
      <input
        ref={inputRef}
        className="stat-value-input"
        value={draft}
        onChange={e => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={e => { if (e.key === 'Enter') commit(); if (e.key === 'Escape') setEditing(false); }}
      />
    );
  }

  return (
    <div
      className={'stat-value editable ' + (colorClass || '')}
      onClick={startEdit}
      title={t('common.clickToEdit')}
    >
      {format ? format(value) : value}
    </div>
  );
}

// The running sync, above the Queue's lists: queued (its playlists are read
// when it starts), then what reading them found (sync_plan)
export function SyncBanner({ plan, label }) {
  if (!plan && !label) return null;
  return (
    <div className="sync-plan-bar" data-tour="sync-plan">
      <span className="sync-plan-spin">⟳</span>
      {!plan ? (
        <span>{tp('sync.banner.queued', { label })}<span className="sync-plan-note">{t('sync.banner.queuedNote')}</span></span>
      ) : (
        <>
          <span className="sync-plan-name">{tp('sync.banner.name', { name: plan.name })}</span>
          <span className="sync-plan-ok" title={t('sync.banner.readHint')}>{tp('sync.banner.read', { total: plan.total })}</span>
          <span className="sync-plan-ok" title={t('sync.banner.haveHint')}>{tp('sync.banner.have', { count: plan.have })}</span>
          {plan.new > 0
            ? <span className="sync-plan-new">{tp('sync.banner.new', { count: plan.new })}</span>
            : <span className="sync-plan-ok">{t('sync.banner.upToDate')}</span>}
          {plan.failed > 0 && <span className="sync-plan-warn">{tp('sync.banner.failed', { count: plan.failed })}</span>}
        </>
      )}
    </div>
  );
}

export function Modal({ title, onClose, children, footer }) {
  React.useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [onClose]);

  return (
    <div className="modal-overlay" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal-box">
        <div className="modal-hud" /><div className="modal-hud-br" />
        <div className="modal-header">
          <div className="modal-title">{title}</div>
          <div className="modal-close" onClick={onClose}><Ico name="x" size={14} /></div>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>
  );
}

export function Notif({ notif, dismiss }) {
  if (!notif) return null;
  return (
    <div className={'notif ' + (notif.type || '')} onClick={dismiss} style={{ cursor: 'pointer' }}>
      <div className="notif-title">{notif.title}</div>
      <div className="notif-body">{notif.body}</div>
      {notif.actions && notif.actions.length > 0 && (
        <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
          {notif.actions.map(a => (
            <button
              key={a.label}
              className={'btn btn-sm ' + (a.primary ? 'btn-primary' : 'btn-secondary')}
              onClick={e => { e.stopPropagation(); a.onClick(); dismiss(); }}
            >
              {a.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function Pipeline({ stage }) {
  const stages = ['fetch', 'meta', 'download', 'merge', 'index', 'writeDb'].map(name => t('pipeline.' + name));
  const idx = { starting: 0, processing: 3, indexing: 4, done: 5 }[stage] ?? 2;

  const items = [];
  stages.forEach((label, i) => {
    const isDone = i < idx;
    const isActive = i === idx;
    items.push(<div key={'d' + i} className={'pl-dot' + (isDone ? ' done' : isActive ? ' active' : '')} />);
    if (i < stages.length - 1) {
      items.push(<div key={'l' + i} className={'pl-line' + (isDone ? ' done' : '')} />);
    }
    items.push(<span key={'lb' + i} className={'pl-label' + (isDone ? ' done' : isActive ? ' active' : '')}>{label}</span>);
    if (i < stages.length - 1) {
      items.push(<div key={'l2' + i} className={'pl-line' + (isDone ? ' done' : '')} />);
    }
  });

  return <div className="pipeline">{items}</div>;
}

// `color` names a channel token (--accent-rgb, --danger-rgb…): a canvas can't resolve var(), so the
// colours are read from the theme when the chart is drawn
export function LineChart({ data, color = '--accent-rgb', height = 120, yFormat }) {
  const ref = React.useRef(null);
  React.useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const w = c.offsetWidth;
    if (!w) return;
    c.width = w; c.height = height;
    const ctx = c.getContext('2d');
    ctx.clearRect(0, 0, w, height);
    if (!data || !data.length) return;
    const pts = data.map(d => d.y);
    const labels = data.map(d => d.x);
    const maxV = Math.max(...pts, 1);
    const pad = { l: 44, r: 8, t: 8, b: 20 };
    const cw = w - pad.l - pad.r, ch = height - pad.t - pad.b;
    const fmt = yFormat || (v => String(Math.round(v)));
    const line = themeRgba(color, 0.85), mono = cssVar('--font-mono');
    [0, 0.5, 1].forEach(f => {
      const y = pad.t + ch * (1 - f);
      ctx.strokeStyle = themeRgba('--chart-axis-rgb', 0.25); ctx.lineWidth = 0.5; ctx.setLineDash([2, 3]);
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + cw, y); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = themeRgba('--chart-axis-rgb', 0.6); ctx.font = '8px ' + mono; ctx.textAlign = 'left';
      ctx.fillText(fmt(maxV * f), 0, y + 3);
    });
    // One point has no line to draw: put it in the middle as a dot
    const xAt = i => pts.length === 1 ? pad.l + cw / 2 : pad.l + i * (cw / (pts.length - 1));
    const yAt = v => pad.t + ch * (1 - v / maxV);
    if (pts.length === 1) {
      ctx.fillStyle = line; ctx.beginPath(); ctx.arc(xAt(0), yAt(pts[0]), 3, 0, 2 * Math.PI); ctx.fill();
    }
    const grad = ctx.createLinearGradient(0, pad.t, 0, pad.t + ch);
    grad.addColorStop(0, themeRgba(color, 0.15)); grad.addColorStop(1, themeRgba('--shadow-rgb', 0));
    if (pts.length > 1) {
      ctx.fillStyle = grad; ctx.beginPath();
      pts.forEach((v, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(v)) : ctx.lineTo(xAt(i), yAt(v))));
      ctx.lineTo(xAt(pts.length - 1), pad.t + ch); ctx.lineTo(pad.l, pad.t + ch); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = line; ctx.lineWidth = 1.5; ctx.beginPath();
      pts.forEach((v, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(v)) : ctx.lineTo(xAt(i), yAt(v))));
      ctx.stroke();
    }
    ctx.fillStyle = themeRgba('--chart-axis-rgb', 0.6); ctx.font = '7px ' + mono; ctx.textAlign = 'center';
    labels.forEach((l, i) => {
      if (i % Math.ceil(labels.length / 8) === 0) {
        ctx.fillText(String(l).slice(5), xAt(i), height - 5);
      }
    });
  }, [data, color, height, yFormat]);
  return <canvas ref={ref} className="chart" height={height} />;
}

// MellowDLP updating itself (app_update events): blocks the page until the
// app closes; the new version opens its own window
const APP_UPDATE_STAGES = {
  downloading: 'DOWNLOADING',
  installing: 'INSTALLING',
  restarting: 'RESTARTING',
};

export function AppUpdateOverlay({ update }) {
  const restarting = update.stage === 'restarting';
  return (
    <div className="modal-overlay app-update-overlay">
      <div className="modal-box" style={{ minWidth: 380, maxWidth: 440 }}>
        <div className="modal-hud" /><div className="modal-hud-br" />
        <div className="modal-header">
          <div className="modal-title">UPDATING TO v{update.version}</div>
        </div>
        <div className="modal-body">
          <div className="prog-row">
            <div className="prog-bar">
              <div className="prog-bar-fill" style={{ width: (update.stage === 'downloading' ? update.pct : 100) + '%' }} />
            </div>
            <div className="prog-pct">{update.stage === 'downloading' ? update.pct + '%' : '✓'}</div>
          </div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', letterSpacing: '0.08em' }}>
            {APP_UPDATE_STAGES[update.stage] || update.stage.toUpperCase()}
          </div>
          <div style={{ fontSize: 12, color: 'var(--t3)', marginTop: 10 }}>
            {restarting
              ? 'MellowDLP closes now and opens again on the new version. Unfinished downloads are offered again.'
              : 'The download is checked against its published checksum before anything is replaced.'}
          </div>
        </div>
      </div>
    </div>
  );
}

// A folder field with history, like a terminal prompt: ↑/↓ step through the
// remembered folders (newest first, narrowed to what was typed), Enter or a
// click keeps one, Esc goes back to what was there. Empty = the default.
export function FolderInput({ value, onChange, recent, placeholder, onBrowse }) {
  const [open, setOpen] = React.useState(false);
  const [idx, setIdx] = React.useState(-1);       // -1: not in the history
  const [typed, setTyped] = React.useState('');   // narrows the list
  const base = React.useRef(value);               // what ↓ / Esc come back to
  const field = React.useRef(null);
  const list = React.useMemo(() => matchFolders(recent || [], typed), [recent, typed]);
  const showMenu = open && list.length > 0;

  // Panels clip their content (overflow: hidden): the list is fixed to the
  // window, under the field, and follows it while the page scrolls
  const [at, setAt] = React.useState(null);
  React.useLayoutEffect(() => {
    if (!showMenu) return undefined;
    const place = () => {
      const r = field.current.getBoundingClientRect();
      setAt({ top: r.bottom + 2, left: r.left, width: r.width });
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    return () => {
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [showMenu]);

  const show = i => {
    setIdx(i);
    onChange(i < 0 ? base.current : list[i]);
  };
  const keep = path => {
    if (path !== undefined) onChange(path);
    setIdx(-1);
    setTyped('');
    setOpen(false);
  };
  const onKeyDown = e => {
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      if (!list.length) return;
      e.preventDefault();
      if (idx < 0) base.current = value;
      setOpen(true);
      const next = stepHistory(idx, e.key === 'ArrowUp' ? 1 : -1, list.length);
      if (next !== idx) show(next);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      keep();
    } else if (e.key === 'Escape' && open) {
      e.preventDefault();
      if (idx >= 0) onChange(base.current);
      keep();
    }
  };

  return (
    <div className="folder-input">
      <div className="folder-field" ref={field}>
        <input
          className="inp-sm"
          value={value}
          placeholder={placeholder}
          spellCheck={false}
          onChange={e => { base.current = e.target.value; setTyped(e.target.value); setIdx(-1); setOpen(true); onChange(e.target.value); }}
          onFocus={() => setOpen(true)}
          onBlur={() => keep()}
          onKeyDown={onKeyDown}
        />
        {value && (
          <span className="folder-clear" title={t('folders.useDefault')} onMouseDown={e => { e.preventDefault(); keep(''); }}>✕</span>
        )}
        {showMenu && at && (
          <div className="folder-menu" style={at}>
            <div className="folder-menu-head">{t('folders.menuHead')}</div>
            {list.map((path, i) => {
              const { name, parent } = splitFolder(path);
              return (
                <div key={path} className={'folder-opt' + (i === idx ? ' active' : '')} title={path}
                  onMouseDown={e => { e.preventDefault(); keep(path); }}>
                  <span className="fo-name">{name}</span>
                  <span className="fo-parent">{parent.replace(/[\\/]$/, '')}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
      {onBrowse && <button className="btn btn-secondary btn-sm" onClick={onBrowse}>{t('folders.browse')}</button>}
    </div>
  );
}

// What's new: the CHANGELOG.md sections since the version last seen (or all
// of them from Config). `entries`: [{version, items: [{title, text}]}]
export function WhatsNewModal({ entries, current, onClose }) {
  return (
    <Modal title="WHAT'S NEW" onClose={onClose}
      footer={<button className="btn btn-primary btn-sm" onClick={onClose}>NICE</button>}>
      <div className="whats-new">
        {entries.map(entry => (
          <div key={entry.version} className="wn-release">
            <div className="wn-version">
              v{entry.version}{entry.version === current && <span className="wn-current">THIS VERSION</span>}
            </div>
            <ul>
              {entry.items.map((item, i) => (
                <li key={i}>
                  {item.title && <span className="wn-title">{item.title}</span>}
                  {item.title && ' — '}
                  {item.text}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Modal>
  );
}

// One block of a long list (hooks.useProgressiveBlocks): drawn again only when its
// items or one of `deps` (everything `render` reads) changed, so the next block
// appearing doesn't redraw the blocks before it
export const ListBlock = React.memo(
  function ListBlock({ items, render }) { return items.map(render); },
  (a, b) => a.items === b.items && a.deps.length === b.deps.length && a.deps.every((d, i) => Object.is(d, b.deps[i])),
);
