// What the server says to the user, in the app's language. The server always answers in English (its log,
// scripts and /api/v1 read the same words whatever the window shows), so the page recognises the texts the
// dictionaries know and says its own:
//   errors.<code>  {title, hint}  yt-dlp's errors as mellow/errors.py explains them
//   server.<id>    any other message, with a {name} where the server puts a value
// In English nothing changes. A text nobody translated (yt-dlp's own words) is shown as it came.
// tests/test_i18n.py checks every English text here is still one the server's code builds.
'use strict';

import { DEFAULT_LANGUAGE, language, t, words } from './i18n.js';
import { fmtNumber } from './util.js';

// Notes the server puts after another text: "HTTP Error 403 — Note: ffmpeg isn't installed…",
// "SponsorBlock was skipped… 1 of 3 links could not be downloaded."
const NOTES = ['ffmpegNote', 'linksFailed'];
const MEASURES = new Set(['size', 'got', 'asked']);        // "1.2" of a text: with the language's decimal separator

const COUNTS = new Set(['failed', 'total', 'max']);         // only digits, so what comes before isn't taken for one

const literal = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// The English texts as patterns, the most telling (the longest) first
let known = null;
function patterns() {
  if (known) return known;
  const errors = words('errors', DEFAULT_LANGUAGE) || {}, server = words('server', DEFAULT_LANGUAGE) || {};
  const messages = Object.entries(server).map(([id, text]) => {
    const names = [];
    const source = text.split(/(\{\w+\})/).map(part => {
      if (!/^\{\w+\}$/.test(part)) return literal(part);
      names.push(part.slice(1, -1));
      return COUNTS.has(names.at(-1)) ? '(\\d+)' : '([^]+?)';
    }).join('');
    return { id, names, text, whole: new RegExp('^' + source + '$'), note: NOTES.includes(id) && new RegExp('^([^]*?)( — | )' + source + '$') };
  }).sort((a, b) => b.text.length - a.text.length);
  known = {
    messages,
    titles: new Map(Object.entries(errors).map(([code, e]) => [e.title, code])),
  };
  return known;
}

// One text of the server's, in the app's language
export function serverText(text) {
  if (language() === DEFAULT_LANGUAGE || typeof text !== 'string' || !text) return text;
  const { messages } = patterns();
  const say = ({ id, names }, values) => t('server.' + id, Object.fromEntries(names.map((name, i) => [name,
    MEASURES.has(name) && /^\d+\.\d+$/.test(values[i]) ? fmtNumber(values[i]) : serverText(values[i])])));
  for (const message of messages) {
    const m = message.whole.exec(text);
    if (m) return say(message, m.slice(1));
  }
  for (const message of messages) {
    const m = message.note && message.note.exec(text);
    if (m) return serverText(m[1]) + m[2] + say(message, m.slice(3));
  }
  return text;
}

const TEXTS = ['error', 'message', 'warning', 'disk_warning', 'install_note', 'ffmpeg_install_note'];

// An answer or an event of the server's with its texts in the app's language (the same object when there
// is nothing to change): its messages, and an explained error's title and hint. A `title` alone is a
// video's, never touched.
export function inOurWords(data) {
  if (language() === DEFAULT_LANGUAGE || !data || typeof data !== 'object' || Array.isArray(data)) return data;
  const changed = {};
  for (const key of TEXTS) {
    const said = serverText(data[key]);
    if (said !== data[key]) changed[key] = said;
  }
  const code = data.hint && patterns().titles.get(data.title);
  if (code) Object.assign(changed, { title: t('errors.' + code + '.title'), hint: t('errors.' + code + '.hint') });
  return Object.keys(changed).length ? { ...data, ...changed } : data;
}

// A list of them: a sync report's failed items, the Queue's jobs
export const eachInOurWords = list => (list || []).map(inOurWords);
