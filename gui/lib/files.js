// Opening a file or a folder, and the system's own dialogs, the same way from every button that does it
// (a finished item, a toast, the Vault, the Feed, Analytics, the status bar, Config): when it can't be
// done (the file is gone, no dialog can be shown) the App says so. No button did: nothing happened.
'use strict';

import { API } from './api.js';

let report = () => {};

// The App hands over how to tell the user: fn(message)
export function onFileProblem(fn) {
  report = fn;
}

const ask = (url, body) => API.post(url, body).catch(e => { report(e.message); return {}; });

// With the program the system opens such a file with
export const openFile = path => ask('/api/vault/open-file', { path });
// In the file manager (a file: its folder, the file selected where that works)
export const openFolder = path => ask('/api/open-folder', { path });
// The chosen path, or "" (cancelled, or no dialog could be shown)
export const pickFolder = (initial = '') => ask('/api/browse-folder', { initial }).then(d => d.path || '');
export const pickFile = (filter = '', initial = '') => ask('/api/browse-file', { filter, initial }).then(d => d.path || '');
