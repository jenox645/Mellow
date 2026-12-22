// Registers the dictionaries (gui/i18n/<id>.json) in node, as gui/i18n/index.js does in the app: a
// module under test that says something to the user says it in English
import { readFileSync } from 'node:fs';

import { LANGUAGES, addLanguage } from '../../gui/lib/i18n.js';

export const dictionaries = Object.fromEntries(LANGUAGES.map(l => [l.id,
  JSON.parse(readFileSync(new URL(`../../gui/i18n/${l.id}.json`, import.meta.url), 'utf8'))]));
for (const [id, dictionary] of Object.entries(dictionaries)) addLanguage(id, dictionary);
