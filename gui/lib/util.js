// Shared formatting helpers.
'use strict';

import {
  DEFAULT_THEME, THEME_PAIRS, THEME_STORAGE_KEY, THEMES, THUMB_RETRY_FIRST_MS, THUMB_RETRY_GROWTH, THUMB_RETRY_MAX_MS,
} from './constants.js';
import { dateLocale, t } from './i18n.js';

// The decimal separator of the app's language ("." in English), looked up once per language
const separators = {};
function decimalSeparator() {
  const locale = dateLocale();
  if (!locale) return '.';
  if (!separators[locale]) separators[locale] = new Intl.NumberFormat(locale).format(1.5)[1];
  return separators[locale];
}

// A number with `digits` decimals (without: as many as it has): 6.0 in English, 6,0 in French
export function fmtNumber(value, digits) {
  return (digits === undefined ? String(value) : Number(value).toFixed(digits)).replace('.', decimalSeparator());
}

// "42%", "42,0 %" in French. Markup that writes the sign as its own text uses tp('units.percent')
export function fmtPct(value, digits) {
  return t('units.percent', { value: fmtNumber(value, digits) });
}

// The sign alone, for markup that draws it smaller than its number: "%", " %" in French
export const pctSign = () => t('units.percent', { value: '' });

// One ordinary space between the number and the unit, in every language: some views split there
export function fmtBytes(b) {
  if (!b && b !== 0) return '—';
  if (b === 0) return '0 ' + t('units.b');
  const k = 1024, sizes = ['b', 'kb', 'mb', 'gb', 'tb'];
  const i = Math.min(Math.floor(Math.log(Math.max(b,1)) / Math.log(k)), 4);
  return fmtNumber(b / Math.pow(k, i), i > 1 ? 1 : 0) + ' ' + t('units.' + sizes[i]);
}

// How far a download is: bytes of bytes, or for a clip (start/end, chapters),
// which ffmpeg cuts and writes in bursts with no size known until it's done,
// the clip's time written of its length ("0:12 / 0:30"). A total guessed
// from its first bytes read "48 B / 322 B"
export function fmtAmount(dl) {
  if (dl && dl.clip_length) return fmtDuration(dl.clip_done || 0) + ' / ' + fmtDuration(dl.clip_length);
  return fmtBytes(dl && dl.downloaded) + ' / ' + fmtBytes(dl && dl.total);
}

// A download's size: a clip's is what it has written so far
export function fmtTotal(dl) {
  return fmtBytes(dl && (dl.clip_length ? dl.downloaded : dl.total));
}

export function fmtSpeed(bps) {
  return fmtBytes(bps || 0) + '/s';
}

export function fmtEta(s) {
  if (!s || s < 0) return '--';
  if (s < 60) return s + 's';
  const m = Math.floor(s / 60), sec = s % 60;
  if (m < 60) return m + ':' + String(sec).padStart(2, '0');
  const h = Math.floor(m / 60);
  return h + ':' + String(m % 60).padStart(2, '0') + ':' + String(sec).padStart(2, '0');
}

export function fmtDuration(s) {
  // 0 is a time ("0:00", a chapter's start); only a missing value is blank
  if (s === null || s === undefined || s === '' || isNaN(s)) return '';
  s = Math.floor(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (h) return h + ':' + String(m).padStart(2, '0') + ':' + String(sec).padStart(2, '0');
  return m + ':' + String(sec).padStart(2, '0');
}

// One formatter for every date: toLocaleDateString() sets its locale up again at
// each call (an open folder of 2,000 files spent 33 ms on it). Same text. Another one once the
// language changes the locale
let dateFormat = null, dateFormatLocale;
export function fmtDate(ts) {
  if (!ts) return '—';
  try {
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return d.toLocaleDateString();      // "Invalid Date", as before
    if (!dateFormat || dateFormatLocale !== dateLocale()) {
      dateFormatLocale = dateLocale();
      dateFormat = new Intl.DateTimeFormat(dateFormatLocale);
    }
    return dateFormat.format(d);
  } catch { return ts; }
}

// A chart's day, "2026-12-22": "12-22" (or "12/22"), day first where the language writes it so ("22/12")
export function fmtChartDay(iso, sep = '-') {
  const [, month, day] = String(iso).split('-');
  return dateLocale() ? new Date(Date.UTC(2024, month - 1, parseInt(day, 10))).toLocaleDateString(dateLocale(), { day: '2-digit', month: '2-digit', timeZone: 'UTC' })
    : month + sep + day;
}

export function fmtTimestamp(ts) {
  if (!ts) return '—';
  try { return new Date(ts).toLocaleString(dateLocale()); } catch { return ts; }
}

// A wait, in the unit it is best read in: "45 MIN", "3 H", "2 D" (rounded up)
export function fmtWait(secs) {
  const s = Math.max(0, Number(secs) || 0);
  if (s < 3600) return t('time.wait.minutes', { count: Math.max(1, Math.ceil(s / 60)) });
  if (s < 86400) return t('time.wait.hours', { count: Math.ceil(s / 3600) });
  return t('time.wait.days', { count: Math.ceil(s / 86400) });
}

export function timeAgo(ts) {
  if (!ts) return '';
  try {
    const diff = Date.now() - new Date(ts).getTime();
    const m = Math.floor(diff / 60000);
    if (m < 1) return t('time.justNow');
    if (m < 60) return t('time.minutes', { count: m });
    const h = Math.floor(m / 60);
    if (h < 24) return t('time.hours', { count: h });
    return t('time.days', { count: Math.floor(h / 24) });
  } catch { return ''; }
}

// A job's kind on its tag: FEED, SYNC (a kind without a name of its own as it is)
export function jobTypeName(type) {
  const key = 'app.jobType.' + type, name = t(key);
  return name === key ? String(type).toUpperCase() : name;
}

// A job's name in the app's language: the server names the ones it makes itself ("Sync — Lofi
// (1 playlist(s))", "Library sync — Chill", "Retry — <link>"); any other is a title or a link
export function jobName(label) {
  const [, kind, rest] = /^(Library sync|Sync|Retry) — ([^]*)$/.exec(label || '') || [];
  if (!kind) return label;
  if (kind === 'Library sync') return t('app.jobName.librarySync', { name: rest });
  if (kind === 'Retry') return t('app.jobName.retry', { name: rest });
  const [, name, count] = /^([^]*) \((\d+) playlist\(s\)\)$/.exec(rest) || [];
  return count ? t('app.jobName.sync', { name, count }) : label;
}

export function platformTagClass(platform) {
  if (!platform) return 'platform-tag default';
  const p = platform.toLowerCase();
  if (p.includes('youtube')) return 'platform-tag youtube';
  if (p.includes('soundcloud')) return 'platform-tag soundcloud';
  return 'platform-tag default';
}


// "90", "1:30" or "1:01:30" → seconds; null when unreadable
export function parseClock(s) {
  const t = String(s || '').trim();
  if (!t) return null;
  if (!/^\d+(\.\d+)?$|^\d+:\d{1,2}(\.\d+)?$|^\d+:\d{1,2}:\d{1,2}(\.\d+)?$/.test(t)) return null;
  return t.split(':').reduce((acc, part) => acc * 60 + parseFloat(part), 0);
}

// Rough output size of a single-video download, from /api/info's
// size_estimates (what yt-dlp would fetch). Converted audio is sized by its
// bitrate; lossless targets by their typical rate. Scaled down for a clip.
// null when the site gave nothing to go on.
export function estimateDownloadBytes(info, { mode, quality, audioFmt, audioQuality, startTime, endTime, chapters }) {
  const est = info && info.size_estimates;
  if (!est) return null;
  const duration = info.duration || 0;
  let bytes;
  if (mode === 'audio') {
    const kbps = audioFmt === 'wav' ? 1411 : audioFmt === 'flac' ? 900 : parseInt(audioQuality, 10);
    bytes = kbps && duration ? duration * kbps * 125 : est.audio;
  } else {
    bytes = est.video && est.video[quality];
  }
  if (!bytes) return null;
  if (duration && chapters && chapters.length) {
    // Only the chosen chapters are downloaded (clip start/end is ignored then)
    const span = chapters.reduce((t, c) => t + Math.max(0, c.end - c.start), 0);
    return span ? bytes * Math.min(span, duration) / duration : bytes;
  }
  const start = parseClock(startTime), end = parseClock(endTime);
  if (duration && (start !== null || end !== null)) {
    const span = Math.min(end !== null ? end : duration, duration) - Math.max(start || 0, 0);
    if (span > 0) bytes = bytes * span / duration;
  }
  return bytes;
}

const QUALITY_HEIGHTS = { '4k': 2160, '1080p': 1080, '720p': 720, '480p': 480, '360p': 360 };

// The quality a single video's download really gets: 1080P on a video whose
// best is 720p saves 720p (/api/info's size_estimates.heights). {label, note}:
// note says why when it isn't what was picked
// A quality's name on a pill or a tag: 1080P, 4K, BEST (a word, in the app's language)
export function qualityName(quality) {
  return quality === 'best' ? t('formats.best') : (quality || '').toUpperCase();
}

export function savedQuality(info, quality) {
  const label = qualityName(quality);
  const heights = info && !info.is_playlist && info.size_estimates && info.size_estimates.heights;
  const got = heights && heights[quality];
  const asked = QUALITY_HEIGHTS[quality];
  if (!got || !asked || got >= asked) return { label, note: null };
  return { label: got >= 2160 ? '4K' : got + 'P', note: t('formats.savedNote', { asked: label, height: got }) };
}

// Playlist positions as yt-dlp's playlist_items wants them: [1,2,3,5,8,9] → "1-3,5,8-9"
export function idxRanges(indexes) {
  const sorted = [...new Set(indexes)].sort((a, b) => a - b);
  const parts = [];
  for (let i = 0; i < sorted.length; i++) {
    const start = sorted[i];
    while (i + 1 < sorted.length && sorted[i + 1] === sorted[i] + 1) i++;
    parts.push(start === sorted[i] ? String(start) : start + '-' + sorted[i]);
  }
  return parts.join(',');
}

// A link (or a yt-dlp "ytsearch5:..." style input) rather than words to search for
export function isLinkLike(text) {
  const t = (text || '').trim();
  return /^[a-z][a-z0-9+.-]*:\S/i.test(t) || /^(www\.)?[\w-]+(\.[\w-]+)+(\/\S*)?$/i.test(t);
}

// A YouTube video opened from a playlist or a Mix ("watch?v=…&list=…", what
// the address bar holds while one plays): {video, playlist, mix} with the
// video alone and the link as it was (yt-dlp reads a Mix only through a
// watch link). null for any other link.
const PLAYLIST_PARAMS = ['list', 'index', 'start_radio', 'pp', 'playnext'];
export function videoInPlaylist(link) {
  const text = (link || '').trim();
  let u;
  try {
    u = new URL(/^[a-z][a-z0-9+.-]*:/i.test(text) ? text : 'https://' + text);
  } catch {
    return null;
  }
  const host = u.hostname.toLowerCase().replace(/^(www|m)\./, '');
  const list = u.searchParams.get('list');
  let id = null;
  if (host === 'youtu.be') id = u.pathname.split('/')[1];
  else if ((host === 'youtube.com' || host === 'music.youtube.com') && u.pathname === '/watch') id = u.searchParams.get('v');
  if (!list || !id) return null;
  PLAYLIST_PARAMS.forEach(k => u.searchParams.delete(k));
  return { video: u.toString(), playlist: text, mix: /^RD/.test(list) };
}

// 1234567 → "1.2M" ("1,2 M" in French)
export function fmtCount(n) {
  if (n == null) return '';
  for (const [size, unit] of [[1e9, 'billion'], [1e6, 'million'], [1e3, 'thousand']]) {
    if (n >= size) return t('units.' + unit, { value: fmtNumber(Number((n / size).toFixed(1))) });
  }
  return String(n);
}

// ── SAVE TO history (the Feed's folder field) ────────────────────────────────

// Remembered folders (newest first) that contain what was typed
export function matchFolders(folders, typed) {
  const q = (typed || '').trim().toLowerCase();
  return q ? folders.filter(f => f.toLowerCase().includes(q)) : folders.slice();
}

// ↑ (+1, older) / ↓ (-1, newer) through `count` entries; -1 is what was typed
export function stepHistory(idx, dir, count) {
  return count ? Math.max(-1, Math.min(count - 1, idx + dir)) : -1;
}

// "C:\Music\Lofi" → { name: 'Lofi', parent: 'C:\Music\' } (either separator)
export function splitFolder(path) {
  const p = String(path || '').replace(/[\\/]+$/, '');
  const i = Math.max(p.lastIndexOf('/'), p.lastIndexOf('\\'));
  return i < 0 ? { name: p, parent: '' } : { name: p.slice(i + 1) || p, parent: p.slice(0, i + 1) };
}

// The status bar's folder: its last `keep` names after "…", in the path's own separator
// ("C:\Users\me\Music\Lo-fi" → "…\Music\Lo-fi"); a short path stays whole
export function shortFolder(path, keep = 2) {
  const p = String(path || '').replace(/(.)[\\/]+$/, '$1');
  const sep = p.includes('\\') ? '\\' : '/';
  const names = p.split(/[\\/]+/).filter(Boolean);
  return names.length <= keep + 1 ? p : '…' + sep + names.slice(-keep).join(sep);
}

// Where `bytes` sits on a log scale from `lo` to `hi` (0…1, clamped): the status bar's disk ruler
export function logScale(bytes, lo, hi) {
  if (!(bytes > 0)) return 0;
  const v = (Math.log10(bytes) - Math.log10(lo)) / (Math.log10(hi) - Math.log10(lo));
  return Math.max(0, Math.min(1, v));
}

// ── Theme (gui/index.html :root, gui/themes/*.css) ────────────────────────────
// Switch the page to a theme (config `ui_theme`) and remember it for index.html's early script, which
// applies it before the next launch's first paint. An unknown id is Classic. Returns the id applied.
export function applyTheme(id) {
  const theme = THEMES.some(t => t.id === id) ? id : DEFAULT_THEME;
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem(THEME_STORAGE_KEY, theme); } catch { /* storage blocked: applied for this session */ }
  return theme;
}

// Config → APPEARANCE's cards: one per theme, except that a pair's two versions (THEME_PAIRS: Classic and
// Classic Light) share the dark one's card, which shows the version in use (the dark one otherwise).
// Each card: { id, name, swatches, pair }: `id` is what picking the card applies, `pair` null or
// { dark, light } for its Dark / Light switch
export function themeCards(current) {
  const cards = [];
  for (const t of THEMES) {
    if (t.hidden && t.id !== current) continue;
    const pair = THEME_PAIRS.find(p => p.dark === t.id || p.light === t.id) || null;
    if (pair && t.id !== pair.dark) continue;
    const shown = pair && current === pair.light ? THEMES.find(x => x.id === pair.light) : t;
    cards.push({ id: shown.id, name: t.name, swatches: shown.swatches, pair });
  }
  return cards;
}

// A canvas can't resolve var(--x): read the token's value when drawing
export function cssVar(name, el) {
  return window.getComputedStyle(el || document.documentElement).getPropertyValue(name).trim();
}

// A canvas drawn at every speed sample (the sidebars' graphs) is fitted to w×h CSS pixels at the screen's
// pixel ratio only when that changed: setting its width or height clears and reallocates it (#144).
// Returns its context, scaled to CSS pixels, or null while it has no width
export function fitCanvas(canvas, w, h, dpr = (typeof window !== 'undefined' && window.devicePixelRatio) || 1) {
  if (!w) return null;
  if (canvas.width !== Math.trunc(w * dpr) || canvas.height !== Math.trunc(h * dpr)) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return ctx;
}

// rgba() from a channel token: themeRgba('--accent-rgb', 0.85) → 'rgba(0,216,255,0.85)' in Classic
export function themeRgba(name, alpha) {
  return `rgba(${cssVar(name)},${alpha})`;
}

// A vault thumbnail asked for again while the server makes it (components/thumb-img.jsx): a URL of its
// own each time (a placeholder is never kept), and a little later each time
export function thumbRetryUrl(src, attempt) {
  return attempt ? src + (src.includes('?') ? '&' : '?') + 'retry=' + attempt : src;
}

export function thumbRetryDelay(attempt) {
  return Math.min(Math.round(THUMB_RETRY_FIRST_MS * THUMB_RETRY_GROWTH ** attempt), THUMB_RETRY_MAX_MS);
}
