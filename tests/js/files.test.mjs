// #142: the same action gives the same result wherever its button is.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';

import './words.mjs';
import { PAGE_ORDER } from '../../gui/lib/constants.js';
import { onFileProblem, openFile, openFolder, pickFile, pickFolder } from '../../gui/lib/files.js';
import { PAGE_NAMES } from '../../gui/lib/slots.js';
import { redownloadBody } from '../../gui/pages/analytics-logic.js';

const answers = (status, body) => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([url, JSON.parse(options.body)]);
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  };
  return calls;
};

test('a file, folder or dialog that cannot be opened is said, and nothing rejects', async () => {
  const said = [];
  onFileProblem(message => said.push(message));
  answers(404, { error: 'File not found' });
  await openFile('/m/gone.mp3');
  await openFolder('/m');
  assert.equal(await pickFolder('/m'), '');
  assert.equal(await pickFile('.txt'), '');
  assert.deepEqual(said, Array(4).fill('File not found'));
  const calls = answers(200, { path: '/m/new' });
  assert.equal(await pickFolder('/m'), '/m/new');
  assert.equal(await pickFile('.txt', '/m/c.txt'), '/m/new');
  assert.deepEqual(calls, [['/api/browse-folder', { initial: '/m' }], ['/api/browse-file', { filter: '.txt', initial: '/m/c.txt' }]]);
  assert.equal(said.length, 4);
});

test('every button that opens or picks something goes through gui/lib/files.js', () => {
  const gui = new URL('../../gui/', import.meta.url);
  const direct = readdirSync(gui, { recursive: true }).map(f => String(f).replaceAll('\\', '/'))
    .filter(f => /\.jsx?$/.test(f) && f !== 'lib/files.js')
    .filter(f => /api\/(vault\/open-file|open-folder|browse-)/.test(readFileSync(new URL(f, gui), 'utf8')));
  assert.deepEqual(direct, []);
});

test('a download from the history keeps its format', () => {
  const row = { url: 'https://x/1', format: 'audio', quality: 'best', container: 'opus' };
  assert.deepEqual(redownloadBody(row), { url: 'https://x/1', mode: 'audio', quality: 'best', audio_format: 'opus' });
  assert.deepEqual(redownloadBody({ url: 'u', format: 'video', quality: '720p', container: 'mkv' }),
    { url: 'u', mode: 'video', quality: '720p', container: 'mkv' });
  // Nothing recorded, or a file kept as the site had it: the server's own default
  assert.deepEqual(redownloadBody({ url: 'u', format: 'audio', container: 'ogg' }), { url: 'u', mode: 'audio', quality: 'best' });
  assert.deepEqual(redownloadBody({ url: 'u' }), { url: 'u', mode: 'video', quality: 'best' });
});

test('the keys 1 to 6 go to the pages there are', () => {
  assert.deepEqual([...PAGE_ORDER].sort(), [...PAGE_NAMES].sort());
});
