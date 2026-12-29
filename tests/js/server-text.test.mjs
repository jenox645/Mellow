// #129: the server's texts in the app's language (gui/lib/server-text.js). That each English text is one
// the server's code still builds: tests/test_i18n.py
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { dictionaries } from './words.mjs';
import { setLanguage } from '../../gui/lib/i18n.js';
import { eachInOurWords, inOurWords, serverText } from '../../gui/lib/server-text.js';

const inFrench = fn => { setLanguage('fr'); try { return fn(); } finally { setLanguage('en'); } };

test('in English every text and every answer is left as it came', () => {
  const answer = { error: 'An update is already running.', title: 'Network problem', hint: 'x' };
  assert.equal(serverText(answer.error), answer.error);
  assert.equal(inOurWords(answer), answer);
});

test("a known text is said in French, with the server's values in it", () => inFrench(() => {
  assert.equal(serverText('An update is already running.'), 'Une mise à jour est déjà en cours.');
  assert.equal(serverText('Only 1.2 GB free on the download drive.'), 'Il ne reste que 1,2 Go sur le disque des téléchargements.');
  assert.equal(serverText('MellowDLP 2.18 is already the latest version.'), 'MellowDLP 2.18 est déjà la dernière version.');
  assert.equal(serverText("MellowDLP 9.9.9 was downloaded but didn't start on this system, so 2.17.0 was put back."),
    'MellowDLP 9.9.9 a été téléchargé mais n’a pas démarré sur ce système : 2.17.0 a été remis en place.');
  assert.equal(serverText('There is already a "Rock (live)" there.'), 'Il y a déjà un « Rock (live) » là-bas.');
  // A value that is itself one of the server's texts
  const { clipKeyframes, keyframesWebm } = dictionaries.en.server;
  assert.match(serverText(clipKeyframes.replace('{why}', keyframesWebm)), /car réencoder en WebM/);
  // The more telling text wins over a shorter one it starts like
  assert.equal(serverText('Not a valid backup zip (bad file)'), 'Ce n’est pas un zip de sauvegarde valide (bad file)');
}));

test('a note after another text, known or not', () => inFrench(() => {
  const { sponsorSkipped, ffmpegNote } = dictionaries.en.server;
  assert.equal(serverText(sponsorSkipped + ' 1 of 3 links could not be downloaded.'),
    dictionaries.fr.server.sponsorSkipped + ' Liens impossibles à télécharger : 1 sur 3.');
  assert.equal(serverText('HTTP Error 418 — ' + ffmpegNote), 'HTTP Error 418 — ' + dictionaries.fr.server.ffmpegNote);
}));

test('what nobody translated, and what is no text, stay as they came', () => inFrench(() => {
  for (const text of ["ERROR: [youtube] abc: Something new", '', null, undefined, 42]) assert.equal(serverText(text), text);
  const event = { status: 'complete', title: 'Network problem', job_label: 'File not found' };      // a video may be called anything
  assert.equal(inOurWords(event), event);
  assert.deepEqual(inOurWords([1]), [1]);
  assert.equal(inOurWords(null), null);
}));

test('an explained error gets its French title and hint, its raw message and action untouched', () => inFrench(() => {
  for (const [code, { title, hint }] of Object.entries(dictionaries.en.errors)) {
    const said = inOurWords({ status: 'error', code, title, hint, message: 'raw words', action: 'open_config' });
    assert.deepEqual(said, { status: 'error', code, ...dictionaries.fr.errors[code], message: 'raw words', action: 'open_config' });
  }
  assert.equal(eachInOurWords([{ title: 'Private video', hint: 'x' }])[0].title, 'Vidéo privée');
  assert.deepEqual(eachInOurWords(undefined), []);
}));

test('every text is recognised as itself, whatever its values', () => inFrench(() => {
  const { server } = dictionaries.en;
  for (const [id, english] of Object.entries(server)) {
    const values = {};
    const text = english.replace(/\{(\w+)\}/g, (_, name) => (values[name] = ['failed', 'total', 'max'].includes(name) ? '7' : '«' + name + '»'));
    const wanted = dictionaries.fr.server[id].replace(/\{(\w+)\}/g, (_, name) => values[name]);
    assert.equal(serverText(text), wanted, id);
  }
}));
