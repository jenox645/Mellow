// The GUIDE: a step-by-step tour of each page. A step points at an element
// marked data-tour="<target>"; the Tour component lights it up and explains
// it. `reveal` opens what the target sits in first: each {click, unless}
// clicks `click` when `unless` is collapsed (OPTIONS, ADVANCED). A step
// without a target (its `id` names it) explains an idea rather than a part of
// the page.
//
// This file holds what the steps do; what they say is in the dictionaries
// (gui/i18n/<id>.json, guide.steps.<tour>.<target or id>): `title`, `text`,
// `tip`, and `missing`, shown when the part isn't on screen: when it appears.
//
// `example` shows a made-up sample inside the card, its words beside the step's:
//   {kind: 'rows', tones}   a list, like the real one: `rows` [{text, sub, badge}]
//   {kind: 'file', lines}   a text file's content, the same in every language: `name`
//   {kind: 'pairs'}         what turns into what: `pairs` [[left, right]]
// `onlyMissing: true` shows it only while the real part isn't on screen.
'use strict';

import { TOUR_CARD_GAP_PX, TOUR_CARD_MARGIN_PX } from './constants.js';
import { language, words } from './i18n.js';

const OPTIONS = { click: 'feed-options-btn', unless: 'feed-options' };

export const TOURS = {
  feed: [
    { target: 'feed-url', example: { kind: 'pairs' } },
    { target: 'feed-paste' },
    { target: 'feed-import', example: { kind: 'file', lines: [
      'https://youtu.be/dQw4w9WgXcQ',
      'https://soundcloud.com/artist/track',
      'https://youtube.com/playlist?list=PL…',
    ] } },
    { target: 'feed-save-to', example: { kind: 'rows' } },
    { target: 'feed-options', reveal: [OPTIONS] },
    { target: 'feed-presets', reveal: [OPTIONS], example: { kind: 'rows' } },
    { target: 'feed-toggles', reveal: [OPTIONS] },
    { target: 'feed-advanced', reveal: [OPTIONS, { click: 'feed-advanced-toggle', unless: 'feed-advanced-body' }], example: { kind: 'pairs' } },
    { target: 'feed-info', example: { onlyMissing: true, kind: 'rows', tones: [null, 'cyan', 'green'] } },
    { target: 'feed-file-name', example: { onlyMissing: true, kind: 'rows', tones: ['cyan'] } },
    { target: 'feed-from-list', example: { onlyMissing: true, kind: 'rows', tones: ['amber'] } },
    { target: 'feed-progress', example: { onlyMissing: true, kind: 'rows', tones: ['cyan', 'green', 'green'] } },
  ],
  queue: [
    { target: 'queue-stats' },
    { target: 'queue-jobs', example: { onlyMissing: true, kind: 'rows', tones: ['cyan', null, 'purple', 'red'] } },
    { target: 'queue-active' },
    { target: 'queue-playlist', example: { kind: 'rows', tones: [null, 'red'] } },
    { target: 'sync-plan', example: { onlyMissing: true, kind: 'rows', tones: ['cyan'] } },
  ],
  vault: [
    { target: 'vault-folders', example: { onlyMissing: true, kind: 'rows', tones: ['cyan', 'red'] } },
    { target: 'vault-add', example: { kind: 'pairs' } },
    { target: null, id: 'sync-modes', example: { kind: 'rows', tones: ['green', 'red'] } },
    { target: null, id: 'archive-file', example: { kind: 'file', lines: [
      'youtube dQw4w9WgXcQ',
      'youtube 5qap5aO4i9A',
      'soundcloud 1873462291',
    ] } },
    { target: 'vault-watch' },
    { target: 'vault-sync-all' },
    { target: 'vault-dupes' },
    { target: 'vault-card-menu', example: { kind: 'pairs' } },
  ],
  vault_folder: [
    { target: 'vault-sync' },
    { target: 'vault-sync-options', example: { kind: 'rows', tones: ['cyan', 'cyan', null] } },
    { target: 'vault-report', example: { kind: 'rows', tones: ['green', 'red'] } },
    { target: 'vault-tools' },
    { target: 'vault-random' },
    { target: 'vault-play-all' },
    { target: 'vault-select' },
    { target: 'vault-view' },
    { target: 'vault-files' },
    { target: 'vault-retag', example: { kind: 'pairs' } },
    { target: 'vault-lengths' },
    { target: 'vault-lyrics' },
    { target: 'vault-playlist' },
    { target: 'vault-open' },
    { target: 'vault-move' },
    { target: 'vault-back' },
  ],
  analytics: [
    { target: 'analytics-range' },
    { target: 'analytics-stats' },
    { target: 'analytics-wrapped' },
    { target: 'analytics-export' },
    { target: 'analytics-charts' },
    { target: 'analytics-sync-health' },
    { target: 'analytics-recent' },
  ],
  signal: [
    { target: 'signal-presets' },
    { target: 'signal-query', example: { kind: 'file', lines: [
      'SELECT uploader, COUNT(*) AS videos',
      'FROM downloads',
      "WHERE platform = 'youtube'",
      'GROUP BY uploader ORDER BY videos DESC',
    ] } },
    { target: 'signal-schema' },
    { target: 'signal-api', example: { kind: 'file', lines: [
      'POST /api/download',
      '{"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "audio"}',
    ] } },
    { target: 'signal-webhooks', example: { kind: 'file', lines: [
      '{"status": "complete",',
      ' "title": "Lofi beats",',
      ' "file_path": "D:/Music/Lofi beats.mp3",',
      ' "file_size": 8421376}',
    ] } },
    { target: 'signal-events' },
  ],
  config: [
    { target: 'config-save' },
    { target: 'config-storage' },
    { target: 'config-template', example: { kind: 'pairs' } },
    { target: 'config-archive', example: { kind: 'file', lines: [
      'youtube dQw4w9WgXcQ',
      'youtube 5qap5aO4i9A',
    ] } },
    { target: 'config-defaults' },
    { target: 'config-auth', example: { kind: 'rows', tones: ['amber', 'amber', 'green'] } },
    { target: 'config-network', example: { kind: 'pairs' } },
    { target: 'config-behavior' },
    { target: 'config-background' },
    { target: 'config-backup' },
    { target: 'config-api' },
    { target: 'config-ffmpeg' },
    { target: 'config-versions' },
    { target: 'config-ytdlp' },
    { target: 'config-js' },
    { target: 'config-log' },
    { target: 'config-appearance' },
    { target: 'config-danger' },
  ],
};

// A theme that draws a page its own way (gui/themes/slots.jsx `pages`) marks the same data-tour parts, but
// where its part looks or is named differently, the step says so in its words: guide.themes.<theme>.<tour>.<target>
// in the dictionaries, the fields that replace the shared step's.

// A step with its words: the example's put where the card draws them
function said({ example, ...step }, text) {
  const { rows, pairs, name, ...rest } = text;
  if (!example) return { ...step, ...rest };
  const { tones = [], ...ex } = example;
  if (ex.kind === 'rows') ex.rows = rows.map((r, i) => ({ ...r, ...(tones[i] && { tone: tones[i] }) }));
  if (ex.kind === 'pairs') ex.pairs = pairs;
  if (ex.kind === 'file') ex.name = name;
  return { ...step, ...rest, example: ex };
}

// The steps of a tour as `theme` shows them, in the app's language. The same array every time for the same
// tour, theme and language: the GUIDE re-runs a step (scrolls, opens panels) when its step object changes.
const built = new Map();
export function tourSteps(id, theme) {
  if (!TOURS[id]) return undefined;
  const key = [id, theme, language()].join('|');
  if (!built.has(key)) {
    const shared = words('guide.steps.' + id) || {}, own = words('guide.themes.' + theme + '.' + id) || {};
    built.set(key, TOURS[id].map(s => said(s, { ...shared[s.target || s.id], ...own[s.target] })));
  }
  return built.get(key);
}

// Which tour the GUIDE button starts: the vault has one for the folder list
// and one for an open folder.
export function tourIdFor(page, vaultFolderOpen) {
  if (page === 'vault' && vaultFolderOpen) return 'vault_folder';
  return TOURS[page] ? page : null;
}

// Where the explanation card goes: below the target if it fits, else above,
// else beside it; always inside the window. Rects are {left, top, width, height}.
export function placeCard(target, card, viewport, gap = TOUR_CARD_GAP_PX, margin = TOUR_CARD_MARGIN_PX) {
  const clampX = x => Math.max(margin, Math.min(x, viewport.width - card.width - margin));
  const clampY = y => Math.max(margin, Math.min(y, viewport.height - card.height - margin));
  if (!target) {
    return { side: 'center', left: clampX((viewport.width - card.width) / 2), top: clampY((viewport.height - card.height) / 2) };
  }
  const below = target.top + target.height + gap;
  if (below + card.height + margin <= viewport.height) {
    return { side: 'below', left: clampX(target.left), top: below };
  }
  const above = target.top - gap - card.height;
  if (above >= margin) {
    return { side: 'above', left: clampX(target.left), top: above };
  }
  const right = target.left + target.width + gap;
  if (right + card.width + margin <= viewport.width) {
    return { side: 'right', left: right, top: clampY(target.top) };
  }
  const left = target.left - gap - card.width;
  if (left >= margin) {
    return { side: 'left', left, top: clampY(target.top) };
  }
  // A target as big as the window: the card sits over its lower part
  return { side: 'over', left: clampX(target.left + 16), top: clampY(viewport.height - card.height - margin) };
}
