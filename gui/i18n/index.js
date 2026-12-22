// Registers every language's dictionary (gui/lib/i18n.js) and applies the one last used before
// the first render: the config, which says which one to use, arrives a moment later (app.jsx).
'use strict';

import { addLanguage, resolveLanguage, setLanguage, LANGUAGE_STORAGE_KEY, LANGUAGE_AUTO } from '../lib/i18n.js';
import en from './en.json';
import fr from './fr.json';

addLanguage('en', en);
addLanguage('fr', fr);

// The system's languages (Chromium's / WebView's, which follow the system's)
export function systemLanguages() {
  try { return navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language]; } catch { return []; }
}

// The page says which language it is in: hyphenation, a screen reader's voice, the browser's translator
function apply(setting) {
  const applied = setLanguage(resolveLanguage(setting || LANGUAGE_AUTO, systemLanguages()));
  document.documentElement.lang = applied;
  return applied;
}

// Applies config ui_language ("auto" or an id) and remembers it for the next start's first paint
export function applyLanguage(setting) {
  const applied = apply(setting);
  try { localStorage.setItem(LANGUAGE_STORAGE_KEY, setting || LANGUAGE_AUTO); } catch { /* storage blocked: this session only */ }
  return applied;
}

let remembered = null;
try { remembered = localStorage.getItem(LANGUAGE_STORAGE_KEY); } catch { /* storage blocked */ }
apply(remembered);
