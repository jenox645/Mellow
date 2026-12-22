// The app's words in the language picked in Config (config ui_language: "auto" = the system's,
// else one of LANGUAGES). Each language is one dictionary, gui/i18n/<id>.json, registered by
// gui/i18n/index.js: a new language is a new file there plus a line in LANGUAGES (and in
// constants.UI_LANGUAGES, which /api/config checks). No React here: node tests it directly
// (tests/js/i18n.test.mjs), and a component re-renders on a change through hooks.useLanguage.
//
// A dictionary nests keys by page ("queue.tabs.pending"). A value is a string with {name}
// placeholders, or a plural: an object with Intl.PluralRules' categories ("one", "other", ...),
// picked by vars.count. A key a language lacks falls back to English, then to the key itself.
'use strict';

// Config's picker, in this order; `name` in its own language (what a reader looks for)
export const LANGUAGES = [
  { id: 'en', name: 'English' },
  { id: 'fr', name: 'Français' },
];
export const DEFAULT_LANGUAGE = 'en';
export const LANGUAGE_AUTO = 'auto';
// The language last applied, read before the config arrives (no English flash at start)
export const LANGUAGE_STORAGE_KEY = 'mellow-language';

const dictionaries = {};
const listeners = new Set();
let current = DEFAULT_LANGUAGE;

export function addLanguage(id, dictionary) {
  dictionaries[id] = dictionary;
}

// The language a setting means: a known id, else ("auto", unknown) the first of the
// system's languages the app has ("fr-CA" → "fr"), else English
export function resolveLanguage(setting, systemLanguages = []) {
  if (setting && setting !== LANGUAGE_AUTO && dictionaries[setting]) return setting;
  for (const tag of systemLanguages || []) {
    const base = String(tag || '').toLowerCase().split('-')[0];
    if (dictionaries[base]) return base;
  }
  return DEFAULT_LANGUAGE;
}

export function language() {
  return current;
}

// The locale dates and times are written in: the system's own in English (as before there were
// languages: an English UI on a British system keeps day/month), else the language's
export function dateLocale() {
  return current === DEFAULT_LANGUAGE ? undefined : current;
}

// Applies a language id (an unknown one: English) and tells every listener; returns the one applied
export function setLanguage(id) {
  const next = dictionaries[id] ? id : DEFAULT_LANGUAGE;
  if (next !== current) {
    current = next;
    listeners.forEach(fn => fn(next));
  }
  return next;
}

// fn(language) after each change; returns the unsubscribe
export function onLanguageChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function lookup(dictionary, key) {
  let node = dictionary;
  for (const part of key.split('.')) {
    if (node === null || typeof node !== 'object' || !(part in node)) return undefined;
    node = node[part];
  }
  return node;
}

const isPlural = value => value !== null && typeof value === 'object' && typeof value.other === 'string';

function fill(text, vars) {
  return text.replace(/\{(\w+)\}/g, (whole, name) => (vars && name in vars ? String(vars[name]) : whole));
}

// The unfilled text of `key` in `lang` (its plural form for vars.count), or null
function template(lang, key, vars) {
  let value = lookup(dictionaries[lang] || {}, key);
  if (typeof value !== 'string' && !isPlural(value)) value = lookup(dictionaries[DEFAULT_LANGUAGE] || {}, key);
  if (isPlural(value)) {
    const category = new Intl.PluralRules(lang).select(Number(vars && vars.count) || 0);
    value = value[category] ?? value.other;
  }
  return typeof value === 'string' ? value : null;
}

// The text of `key` in `lang`
export function translate(lang, key, vars) {
  const text = template(lang, key, vars);
  return text === null ? key : fill(text, vars);
}

// The text of `key` in the current language
export function t(key, vars) {
  return translate(current, key, vars);
}

// t() as parts, split at its placeholders: [2, " QUEUED · ", 0, " ACTIVE"]. For markup that put values
// between words ({n} QUEUED): the same text nodes as before, so the browser lays the line out exactly
// as it did (one string shifts a glyph by a fraction of a pixel); a value may be a React element
export function tp(key, vars) {
  const text = template(current, key, vars);
  if (text === null) return [key];
  return text.split(/(\{\w+\})/).filter(Boolean)
    .map(part => (/^\{\w+\}$/.test(part) && vars && part.slice(1, -1) in vars ? vars[part.slice(1, -1)] : part));
}

// Everything under `key` in the current language (or `lang`), a text it lacks in English: for a block whose parts the
// caller doesn't name one by one (a GUIDE step's words, gui/lib/tours.js)
export function words(key, lang = current) {
  const fill = (english, own) => {
    if (english === null || typeof english !== 'object') return own === undefined ? english : own;
    const from = own && typeof own === 'object' ? own : {};
    if (Array.isArray(english)) return english.map((item, i) => fill(item, from[i]));
    return Object.fromEntries(Object.entries(english).map(([name, item]) => [name, fill(item, from[name])]));
  };
  return fill(lookup(dictionaries[DEFAULT_LANGUAGE] || {}, key), lookup(dictionaries[lang] || {}, key));
}

// Every key of a dictionary ("queue.tabs.pending"), a plural counting as one key
export function keysOf(dictionary, prefix = '') {
  const keys = [];
  for (const [name, value] of Object.entries(dictionary)) {
    const key = prefix ? prefix + '.' + name : name;
    if (typeof value === 'string' || isPlural(value)) keys.push(key);
    else if (value && typeof value === 'object') keys.push(...keysOf(value, key));
  }
  return keys;
}
