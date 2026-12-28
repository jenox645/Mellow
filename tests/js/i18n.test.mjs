// #129: the i18n layer (gui/lib/i18n.js) and the dictionaries (gui/i18n/<id>.json): every language
// has every key, with the same {placeholders}; plurals, fallbacks and the system language; and the
// pages already translated keep no English in their markup (TRANSLATED, grown page by page).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';

import { dictionaries } from './words.mjs';
import { FORMAT_TOGGLES } from '../../gui/lib/constants.js';
import {
  LANGUAGES, addLanguage, keysOf, language, onLanguageChange, resolveLanguage, setLanguage, t, tp, translate,
} from '../../gui/lib/i18n.js';

const root = new URL('../../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');

function valueAt(dictionary, key) {
  return key.split('.').reduce((node, part) => node[part], dictionary);
}

function placeholders(value) {
  const texts = typeof value === 'string' ? [value] : Object.values(value);
  return texts.map(text => [...text.matchAll(/\{(\w+)\}/g)].map(m => m[1]).sort().join(','));
}

test('every language has exactly the English keys', () => {
  const english = keysOf(dictionaries.en).sort();
  assert.ok(english.length > 50);
  for (const [id, dictionary] of Object.entries(dictionaries)) {
    assert.deepEqual(keysOf(dictionary).sort(), english, id);
  }
});

test('every translation has the same placeholders as the English', () => {
  for (const key of keysOf(dictionaries.en)) {
    const wanted = new Set(placeholders(valueAt(dictionaries.en, key)));
    for (const [id, dictionary] of Object.entries(dictionaries)) {
      for (const found of placeholders(valueAt(dictionary, key))) {
        // A plural form may leave out {count} ("one" written as a word) and English's {s} (the plural
        // ending English keeps as its own text: "song{s}", the same text nodes as before), but never
        // invents one
        const optional = w => w.split(',').filter(x => x !== 'count' && x !== 's').join(',');
        assert.ok(wanted.has(found) || [...wanted].some(w => optional(w) === found || optional(w) === optional(found)),
          `${id} ${key}: {${found}} vs {${[...wanted]}}`);
      }
    }
  }
});

test('placeholders, plurals and the English fallback', () => {
  assert.equal(translate('en', 'queue.jobs.counts', { queued: 2, active: 1 }), '2 QUEUED · 1 ACTIVE');
  assert.equal(translate('fr', 'queue.list.doneCount', { count: 1 }), '1 FAIT');
  assert.equal(translate('fr', 'queue.list.doneCount', { count: 0 }), '0 FAIT');        // French: 0 is singular
  assert.equal(translate('fr', 'queue.list.doneCount', { count: 3 }), '3 FAITS');
  assert.equal(translate('en', 'queue.list.doneCount', { count: 3 }), '3 DONE');
  addLanguage('xx', { queue: { title: 'Q' } });
  assert.equal(translate('xx', 'queue.title'), 'Q');
  assert.equal(translate('xx', 'queue.clearQueue'), 'CLEAR QUEUE');                 // missing: English
  assert.equal(translate('xx', 'no.such.key'), 'no.such.key');
  assert.equal(translate('en', 'queue.jobs.startsAt'), 'Starts {when}');           // a missing var stays visible
});

test("English's {s}: a plural ending of its own, which another language leaves out", () => {
  assert.deepEqual(tp('vault.delete.files', { count: 2, s: 's' }), [2, ' file', 's']);
  assert.equal(translate('en', 'vault.delete.files', { count: 1, s: '' }), '1 file');
  assert.equal(translate('fr', 'vault.delete.files', { count: 2, s: 's' }), '2 fichiers');
  assert.equal(translate('fr', 'vault.delete.files', { count: 1, s: '' }), '1 fichier');
});

test('tp splits the text at its placeholders, as the markup did before ({n} QUEUED)', () => {
  assert.deepEqual(tp('queue.jobs.counts', { queued: 2, active: 0 }), [2, ' QUEUED · ', 0, ' ACTIVE']);
  assert.deepEqual(tp('queue.list.moreInFolder', { count: 5 }), ['+', 5, ' more already in the folder']);
  const element = { type: 'b' };
  assert.deepEqual(tp('sync.banner.name', { name: element }), ['SYNC — ', element]);
  setLanguage('fr');
  assert.deepEqual(tp('queue.list.moreInFolder', { count: 1 }), ['+', 1, ' autre déjà dans le dossier']);
  setLanguage('en');
});

test('the system language picks a language MellowDLP has, else English', () => {
  assert.equal(resolveLanguage('auto', ['fr-CA', 'en-US']), 'fr');
  assert.equal(resolveLanguage('auto', ['de-DE', 'fr']), 'fr');
  assert.equal(resolveLanguage('auto', ['de-DE']), 'en');
  assert.equal(resolveLanguage('auto', []), 'en');
  assert.equal(resolveLanguage('fr', ['en-US']), 'fr');
  assert.equal(resolveLanguage('nope', ['en-US']), 'en');
});

test('a change of language reaches every listener, and t follows it', () => {
  const heard = [];
  const stop = onLanguageChange(lang => heard.push(lang));
  assert.equal(setLanguage('fr'), 'fr');
  assert.equal(t('queue.empty.headline'), 'FILE VIDE');
  assert.equal(setLanguage('fr'), 'fr');                                            // no change, no call
  assert.equal(setLanguage('zz'), 'en');                                            // unknown: English
  stop();
  setLanguage('fr');
  assert.deepEqual(heard, ['fr', 'en']);
  setLanguage('en');
  assert.equal(language(), 'en');
});

// Pages whose words are all in the dictionaries: no English left in their markup
const TRANSLATED = ['gui/pages/queue.jsx', 'gui/pages/feed.jsx', 'gui/components/pending-list.jsx', 'gui/pages/signal.jsx',
  'gui/pages/vault.jsx', 'gui/components/vault-modals.jsx', 'gui/pages/analytics.jsx',
  'gui/pages/config.jsx', 'gui/components/desktop-app.jsx', 'gui/components/api-access.jsx',
  'gui/app.jsx', 'gui/components/common.jsx',
  ...['tour', 'chrome', 'loading', 'victory', 'titlebar'].map(name => `gui/components/${name}.jsx`),
  ...['feed', 'queue', 'vault', 'analytics', 'signal', 'config', 'chrome', 'victory', 'splash'].map(name => `gui/themes/tactical/${name}.jsx`)];
// What may stay as written: symbols, and the Japanese subtitles (they stay as they are)
const ALLOWED = /^[\s\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}⋮▶⏸✓↓/—·%+()'`{}.,:-]*$/u;

// Names and codes that are the same in every language
const CODE = new Set(['MELLOW ·', 'CTRL+ENTER', '/API/V1', 'NULL', '~/.MELLOW_DLP.JSON', 'OP-END', 'DLP', 'MELLOW', 'TLM', 'ADMIN',
  'DLP-01', 'LOCK', 'SYS//BOOT', 'MELLOWDLP', 'OPS CONSOLE', 'MELLOWDLP // OPS CONSOLE', 'VID', 'AUD', 'G', 'T+', 'S', '0.0 — 3.0 S']);

function englishIn(source) {
  const found = [];
  // Text between tags: <div>QUEUE EMPTY</div> (a tag's > follows a name, a quote, a brace or a slash;
  // a comparison's ` > 0` follows a space)
  for (const m of source.matchAll(/(?<=["}\w/])>([^<>{}]*)</g)) {
    // Code between two elements (`) : tab === 'x' ? (`, `);  return (`, `);  if (i <`) is no text
    if (/===|&&|\|\||\) :|\? \(|\breturn \(|^\);\s/.test(m[1])) continue;
    // nor is a ternary's next branch, between two elements (`</span>\n  : sysInfo.ffmpeg\n  ? <span>`)
    if (/^\s*:[^]*\?\s*$/.test(m[1])) continue;
    if (/[A-Za-z]/.test(m[1]) && !ALLOWED.test(m[1]) && !CODE.has(m[1].trim())) found.push(m[1].trim());
  }
  // Words in attributes a reader sees
  for (const m of source.matchAll(/\b(title|aria-label|placeholder|alt)="([^"]*)"/g)) {
    if (/[A-Za-z]{2}/.test(m[2]) && !m[2].startsWith('https://')) found.push(`${m[1]}="${m[2]}"`);
  }
  return found;
}

test('the translated pages keep no English in their markup', () => {
  for (const path of TRANSLATED) assert.deepEqual(englishIn(read(path)), [], path);
});

// Words in code: a toast's title or text, a button's label ({ label: 'LATER' }), an effect's title
const IN_CODE = ['gui/app.jsx', 'gui/lib/downloads.js', 'gui/components/chrome.jsx', 'gui/components/common.jsx',
  'gui/components/vault-modals.jsx', 'gui/components/desktop-app.jsx', 'gui/components/api-access.jsx',
  // (not signal-logic.js: its presets' `label` is what signal.presets.<id> translates)
  ...['feed', 'queue', 'vault', 'analytics', 'config'].map(name => `gui/pages/${name}-logic.js`)];
function englishInCode(source) {
  return [...source.matchAll(/(?:showNotif\(|\b(?:title|body|label|text)(?:=\{|: ))[^\n]*?(['"`])([A-Z][A-Za-z' ]{2,}[^'"`]*)\1/g)].map(m => m[2]);
}

test('no English in the toasts, labels and titles the code writes', () => {
  assert.deepEqual(englishInCode("showNotif('Update Failed', e.message)"), ['Update Failed']);
  assert.deepEqual(englishInCode("{ label: t('notify.later') }"), []);
  for (const path of IN_CODE) assert.deepEqual(englishInCode(read(path)), [], path);
});

test('counts are words, not "file(s)" (#142)', () => {
  // A sync job's name is the server's own label, and "(s)" alone is seconds
  const asWritten = key => key.startsWith('server.') || key === 'app.jobName.sync';
  for (const [id, dictionary] of Object.entries(dictionaries)) {
    assert.deepEqual(keysOf(dictionary).filter(key => !asWritten(key) && /[a-z]\((?:s|x|es)\)/.test(JSON.stringify(valueAt(dictionary, key)))), [], id);
  }
});

test('the button that shows a folder has one name, wherever it is (#142)', () => {
  const buttons = ['vault.menu.open', 'vault.file.explorer', 'vault.folder.open', 'vault.stats.open', 'tactical.vault.openExplorer'];
  for (const [id, name] of [['en', 'open folder'], ['fr', 'ouvrir le dossier']]) {
    assert.deepEqual(buttons.filter(key => valueAt(dictionaries[id], key).toLowerCase() !== name), [], id);
  }
  // "Explorer" is Windows' name for it: not in another text (the GUIDE's), nor in a theme that isn't translated
  const says = text => /open in explorer/i.test(text);
  assert.deepEqual(keysOf(dictionaries.en).filter(key => says(JSON.stringify(valueAt(dictionaries.en, key)))), []);
  const gui = new URL('../../gui/', import.meta.url);
  assert.deepEqual(readdirSync(gui, { recursive: true }).map(String).filter(f => /\.jsx?$/.test(f) && says(readFileSync(new URL(f, gui), 'utf8'))), []);
});

test('the French is written with ’, never the typewriter\'s \'', () => {
  assert.deepEqual(keysOf(dictionaries.fr).filter(key => JSON.stringify(valueAt(dictionaries.fr, key)).includes("'")), []);
});

// "Config → Réseau → Forcer IPv4": every step must be a name Config really shows in that language
const textsUnder = node => (typeof node === 'string' ? [node] : Object.values(node).flatMap(textsUnder));
test("directions to a part of Config use Config's own names", () => {
  for (const [id, dictionary] of Object.entries(dictionaries)) {
    // The longest first: "Network" alone would do for "Network Settings"
    const names = textsUnder(dictionary.config).map(text => text.toLowerCase()).sort((x, y) => y.length - x.length);
    let seen = 0;
    for (const key of keysOf(dictionary)) {
      for (const text of textsUnder(valueAt(dictionary, key)).map(x => x.toLowerCase())) {
        for (const { index } of text.matchAll(/config → /g)) {
          // Each step is a name, then another arrow or the rest of the sentence
          for (let rest = text.slice(index + 'config'.length); rest.startsWith(' → '); seen++) {
            rest = rest.slice(3);
            const name = names.find(n => rest.startsWith(n) && !/^[\p{L}\d]/u.test(rest.slice(n.length)));
            assert.ok(name, `${id} ${key}: "${rest.slice(0, 50)}" isn't in Config`);
            rest = rest.slice(name.length);
          }
        }
      }
    }
    assert.ok(seen >= 8, id + ': ' + seen);
  }
});

// The GUIDE names buttons and tabs in capitals ("TOUT SYNCHRO met en file…"): each must be on some page
// in that language, or the reader looks for a button that isn't there
const NOT_BUTTONS = new Set(['CLIP', 'MIX', 'MP4', 'MP3', 'MKV', 'M4A', 'M4A/AAC/OPUS', 'FLAC/WAV', 'FLAC', 'WEBM', 'MELLOWDLP', 'YOUTUBE', 'CSV', 'SQL',
  'SELECT', 'HTTP', 'JSON', 'API', 'VLC', 'LRCLIB', 'EXPORT CSV', 'PC', 'VID', 'AUD', 'GUIDE', 'VAULT', 'M4A/AAC']);
test("the GUIDE's names in capitals are on the pages", () => {
  for (const [id, dictionary] of Object.entries(dictionaries)) {
    const { guide, ...pages } = dictionary;
    const shown = textsUnder(pages).join('\n').toUpperCase() + '\n' + textsUnder(guide.names).join('\n');
    const missing = [];
    for (const key of keysOf(guide.steps).concat()) {
      if (/\.(rows|pairs|name)\b/.test(key)) continue;
      for (const [name] of valueAt(guide.steps, key).matchAll(/(?<![\p{L}\d_.])\p{Lu}[\p{Lu}’'-]+(?:[ ][\p{Lu}][\p{Lu}’'-]*)*(?![\p{L}\d_])/gu)) {
        if (!NOT_BUTTONS.has(name) && !shown.includes(name)) missing.push(id + ' ' + key + ': ' + name);
      }
    }
    assert.deepEqual(missing, []);
  }
});

test('the scan finds English where it is', () => {
  assert.deepEqual(englishIn('<div className="x">QUEUE EMPTY</div><span title="Run later">▶</span>'),
    ['QUEUE EMPTY', 'title="Run later"']);
  assert.deepEqual(englishIn("<div>キュー / {t('queue.label')}</div><span>⋮⋮</span>"), []);
  assert.deepEqual(englishIn("<span>{a}</span>\n  : ready\n  ? <span>{b}</span>"), []);
});

test('every download option has its name (and its hint) in every language', () => {
  for (const [id, dictionary] of Object.entries(dictionaries)) {
    for (const toggle of FORMAT_TOGGLES) {
      assert.equal(typeof dictionary.formats.toggles[toggle.key], 'string', `${id} formats.toggles.${toggle.key}`);
      if (toggle.hint) assert.equal(typeof dictionary.formats.hints[toggle.key], 'string', `${id} formats.hints.${toggle.key}`);
    }
  }
  // English says what it said before there were languages
  for (const toggle of FORMAT_TOGGLES) {
    assert.equal(dictionaries.en.formats.toggles[toggle.key], toggle.label);
    if (toggle.hint) assert.equal(dictionaries.en.formats.hints[toggle.key], toggle.hint);
  }
});

test("no number is written in the system's language instead of the app's", () => {
  const files = readdirSync(new URL('../../gui/', import.meta.url), { recursive: true }).map(String).filter(f => /\.jsx?$/.test(f)
    && !/themes.(?:archive|studio)/.test(f));                                        // hidden, not translated yet
  assert.ok(files.length > 30);
  const found = files.flatMap(f => (readFileSync(new URL(`../../gui/${f.replaceAll('\\', '/')}`, import.meta.url), 'utf8')
    .match(/toLocale(?:Time)?String\(\)|(?:pct|rate|percent)\w* \+ '%'/g) || []).map(m => `${f}: ${m}`));
  assert.deepEqual(found, []);
});
