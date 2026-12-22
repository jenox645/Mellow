// node --test tests/js — frontend helpers (gui/lib/util.js, formats.js)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import {
  applyTheme, themeCards, estimateDownloadBytes, fitCanvas, fmtAmount, fmtBytes, fmtTotal, savedQuality, fmtCount, fmtDate, fmtDuration,
  fmtChartDay, fmtPct, pctSign, fmtSpeed, fmtTimestamp, fmtWait, idxRanges, isLinkLike, jobName, jobTypeName, matchFolders,
  logScale, parseClock, shortFolder, splitFolder, stepHistory, themeRgba, thumbRetryDelay, thumbRetryUrl, videoInPlaylist,
} from '../../gui/lib/util.js';
import { defaultToggles, togglesFor, togglesFrom } from '../../gui/lib/formats.js';
import { qualityName, timeAgo } from '../../gui/lib/util.js';
import { LANGUAGES, addLanguage, setLanguage } from '../../gui/lib/i18n.js';

// The words util.js writes come from the dictionaries (gui/i18n/<id>.json), registered as the app does
for (const { id } of LANGUAGES) {
  addLanguage(id, JSON.parse(readFileSync(new URL(`../../gui/i18n/${id}.json`, import.meta.url), 'utf8')));
}

test('idxRanges compresses playlist positions', () => {
  assert.equal(idxRanges([9, 1, 2, 3, 5, 8, 3]), '1-3,5,8-9');
  assert.equal(idxRanges([4]), '4');
  assert.equal(idxRanges([]), '');
});

test('isLinkLike tells links from search words', () => {
  for (const link of ['https://youtu.be/x', 'youtube.com/watch?v=abc', 'www.example.org', 'ytsearch5:lofi']) {
    assert.ok(isLinkLike(link), link);
  }
  for (const words of ['lofi beats', 'daft punk - one more time', 'music.mp3 remix', '']) {
    assert.ok(!isLinkLike(words), words);
  }
});

test('formatting', () => {
  assert.equal(fmtDuration(0), '0:00');
  assert.equal(fmtDuration(3725.9), '1:02:05');
  assert.equal(fmtDuration(null), '');
  assert.equal(fmtCount(1500), '1.5K');
  assert.equal(fmtCount(2300000), '2.3M');
  assert.equal(fmtCount(1000000), '1M');
  assert.equal(fmtCount(null), '');
  assert.equal(fmtBytes(1536), '2 KB');
  assert.equal(fmtBytes(31 * 1024 * 1024), '31.0 MB');
  assert.equal(fmtBytes(0), '0 B');
  assert.equal(fmtBytes(null), '—');
});

test('parseClock', () => {
  assert.equal(parseClock('90'), 90);
  assert.equal(parseClock('1:30'), 90);
  assert.equal(parseClock('1:01:30'), 3690);
  assert.equal(parseClock('1:3x'), null);
  assert.equal(parseClock(''), null);
});

test('estimateDownloadBytes follows quality, bitrate, clip and chapters', () => {
  const info = { duration: 100, size_estimates: { video: { '1080p': 1000, '720p': 400 }, audio: 50 } };
  const base = { mode: 'video', quality: '1080p', audioFmt: 'mp3', audioQuality: 'best', startTime: '', endTime: '' };
  assert.equal(estimateDownloadBytes(info, base), 1000);
  assert.equal(estimateDownloadBytes(info, { ...base, quality: '720p' }), 400);
  assert.equal(estimateDownloadBytes(info, { ...base, startTime: '0:10', endTime: '0:60' }), 500);
  assert.equal(estimateDownloadBytes(info, { ...base, chapters: [{ start: 0, end: 25 }] }), 250);
  assert.equal(estimateDownloadBytes(info, { ...base, mode: 'audio', audioQuality: '128' }), 100 * 128 * 125);
  assert.equal(estimateDownloadBytes(info, { ...base, mode: 'audio' }), 50);  // "best": the stream itself
  assert.equal(estimateDownloadBytes({ duration: 5 }, base), null);
});

test('toggles: defaults, values from a preset, per media', () => {
  const d = defaultToggles();
  assert.equal(d.embed_thumbnail, true);
  assert.equal(d.sponsorblock, false);
  assert.deepEqual(togglesFrom({ sponsorblock: 1, embed_thumbnail: null }), { ...d, sponsorblock: true });
  const video = togglesFor('video').map(t => t.key);
  const audio = togglesFor('audio').map(t => t.key);
  assert.ok(video.includes('embed_subs') && !video.includes('normalize_audio'));
  assert.ok(audio.includes('normalize_audio') && !audio.includes('embed_subs'));
});

test('SAVE TO history: filter by what was typed, step with the arrows, split for display', () => {
  const recent = ['D:\\Music\\Lofi', '/home/me/Videos', 'D:\\Music\\Jazz'];
  assert.deepEqual(matchFolders(recent, ''), recent);
  assert.deepEqual(matchFolders(recent, '  music '), ['D:\\Music\\Lofi', 'D:\\Music\\Jazz']);
  assert.deepEqual(matchFolders(recent, 'nope'), []);
  // -1 is the typed text; ↑ walks back to the oldest and stops, ↓ comes back
  assert.equal(stepHistory(-1, 1, 3), 0);
  assert.equal(stepHistory(2, 1, 3), 2);
  assert.equal(stepHistory(0, -1, 3), -1);
  assert.equal(stepHistory(-1, -1, 3), -1);
  assert.equal(stepHistory(-1, 1, 0), -1);
  assert.deepEqual(splitFolder('D:\\Music\\Lofi\\'), { name: 'Lofi', parent: 'D:\\Music\\' });
  assert.deepEqual(splitFolder('/home/me/Videos'), { name: 'Videos', parent: '/home/me/' });
  assert.deepEqual(splitFolder('Downloads'), { name: 'Downloads', parent: '' });
});

test('videoInPlaylist finds a video opened from a playlist or a Mix', () => {
  const mix = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ&start_radio=1';
  assert.deepEqual(videoInPlaylist(mix),
    { video: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', playlist: mix, mix: true });
  const pl = 'https://youtube.com/watch?v=abc123&list=PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG&index=4&si=share';
  assert.deepEqual(videoInPlaylist(pl),
    { video: 'https://youtube.com/watch?v=abc123&si=share', playlist: pl, mix: false });
  assert.equal(videoInPlaylist('https://youtu.be/abc123?list=PLx&t=42').video, 'https://youtu.be/abc123?t=42');
  assert.equal(videoInPlaylist('music.youtube.com/watch?v=abc&list=RDAMVMabc').video,
    'https://music.youtube.com/watch?v=abc');
  assert.equal(videoInPlaylist('https://m.youtube.com/watch?v=abc&list=PLx').video, 'https://m.youtube.com/watch?v=abc');
  for (const other of [
    'https://www.youtube.com/playlist?list=PLx',      // a playlist link is meant as one
    'https://www.youtube.com/watch?v=abc',
    'https://example.com/watch?v=abc&list=PLx',
    'lofi beats', '', null,
  ]) {
    assert.equal(videoInPlaylist(other), null, String(other));
  }
});

test('fmtWait says how long until auto-sync tries again', () => {
  assert.equal(fmtWait(20), '1 MIN');
  assert.equal(fmtWait(45 * 60), '45 MIN');
  assert.equal(fmtWait(3600), '1 H');
  assert.equal(fmtWait(3 * 3600 - 1), '3 H');
  assert.equal(fmtWait(26 * 3600), '2 D');
  assert.equal(fmtWait(null), '1 MIN');
  setLanguage('fr');
  assert.equal(fmtWait(26 * 3600), '2 J');
  setLanguage('en');
});

// The theme helpers touch `document` only when called: stand-ins for the page
function fakePage(tokens = {}) {
  const stored = {};
  globalThis.document = { documentElement: { dataset: {} } };
  globalThis.localStorage = { setItem: (k, v) => { stored[k] = v; } };
  globalThis.window = { getComputedStyle: () => ({ getPropertyValue: name => tokens[name] || '' }) };
  return stored;
}

test('applyTheme switches the page and remembers the theme; an unknown id is Classic', () => {
  const stored = fakePage();
  assert.equal(applyTheme('archive'), 'archive');
  assert.equal(document.documentElement.dataset.theme, 'archive');
  assert.equal(stored['mellow-theme'], 'archive');
  for (const unknown of ['dark', 'neon', '', null, undefined]) {
    assert.equal(applyTheme(unknown), 'classic');
    assert.equal(document.documentElement.dataset.theme, 'classic');
  }
  globalThis.localStorage = { setItem: () => { throw new Error('blocked'); } };
  assert.equal(applyTheme('tactical'), 'tactical');   // storage blocked: still applied
  assert.equal(document.documentElement.dataset.theme, 'tactical');
});

test('themeCards: Classic and Classic Light are one card showing the version in use', () => {
  const ids = cards => cards.map(c => c.id);
  assert.deepEqual(ids(themeCards('classic')), ['classic', 'tactical']);                         // Archive and Studio are hidden
  assert.deepEqual(ids(themeCards('archive')), ['classic', 'archive', 'tactical']);              // …unless one is in use
  assert.deepEqual(ids(themeCards('studio')), ['classic', 'tactical', 'studio']);
  const light = themeCards('classic-light');
  assert.deepEqual(ids(light), ['classic-light', 'tactical']);
  assert.equal(light[0].name, 'Classic');
  assert.deepEqual(light[0].pair, { dark: 'classic', light: 'classic-light' });
  assert.equal(light[0].swatches[0], '#ECEEF1');                                      // the light version's colours
  assert.equal(themeCards('classic')[0].swatches[0], '#07090F');
  assert.equal(light[1].pair, null);
});

test('themeRgba builds a canvas colour from a channel token', () => {
  fakePage({ '--accent-rgb': ' 0,216,255 ' });
  assert.equal(themeRgba('--accent-rgb', 0.85), 'rgba(0,216,255,0.85)');
});

test('status bar: the folder shortened to its last names, the disk on a log scale', () => {
  assert.equal(shortFolder('C:\\Users\\me\\Music\\Lo-fi'), '…\\Music\\Lo-fi');
  assert.equal(shortFolder('/home/me/Downloads/MellowDLP/'), '…/Downloads/MellowDLP');
  assert.equal(shortFolder('D:\\Music\\Lo-fi'), 'D:\\Music\\Lo-fi');          // short enough already
  assert.equal(shortFolder('/home/me'), '/home/me');
  assert.equal(shortFolder('/'), '/');
  assert.equal(shortFolder(''), '');
  assert.equal(shortFolder(null), '');
  assert.equal(shortFolder('\\\\nas\\share\\Music\\Jazz'), '…\\Music\\Jazz');  // a network share
  const GB = 1024 ** 3;
  assert.equal(logScale(GB, GB / 10, 1000 * GB), 0.25);
  assert.equal(logScale(100 * GB, GB / 10, 1000 * GB), 0.75);
  assert.equal(logScale(5000 * GB, GB / 10, 1000 * GB), 1);
  assert.equal(logScale(1, GB / 10, 1000 * GB), 0);
  assert.equal(logScale(0, GB / 10, 1000 * GB), 0);
  assert.equal(logScale(null, GB / 10, 1000 * GB), 0);
});

test('a thumbnail being made is asked for again under a new URL, a little later each time', () => {
  const src = '/api/vault/thumb?path=%2Fm%2Fclip.mkv&v=17';
  assert.equal(thumbRetryUrl(src, 0), src);
  assert.equal(thumbRetryUrl(src, 3), src + '&retry=3');
  assert.equal(thumbRetryUrl('/x.jpg', 1), '/x.jpg?retry=1');
  const delays = [0, 1, 2, 3, 10, 30].map(thumbRetryDelay);
  assert.deepEqual(delays.slice(0, 4), [150, 240, 384, 614]);
  assert.equal(delays[4], 3000);                       // capped
  assert.equal(delays[5], 3000);
});

test('the Feed says the quality a video really gets, not one it promised', () => {
  const info = { size_estimates: { heights: { best: 720, '4k': 720, '1080p': 720, '720p': 720, '480p': 360 } } };
  assert.deepEqual(savedQuality(info, '1080p'), { label: '720P', note: "1080P picked: this video's best is 720p" });
  assert.deepEqual(savedQuality(info, '720p'), { label: '720P', note: null });
  assert.deepEqual(savedQuality(info, 'best'), { label: 'BEST', note: null });
  assert.equal(savedQuality(info, '480p').label, '360P');
  assert.equal(savedQuality({ size_estimates: { heights: { '4k': 2160 } } }, '4k').label, '4K');
  assert.deepEqual(savedQuality(null, '1080p'), { label: '1080P', note: null });                  // not analyzed
  assert.deepEqual(savedQuality({ is_playlist: true, size_estimates: info.size_estimates }, '1080p').label, '1080P');
  setLanguage('fr');
  assert.deepEqual(savedQuality(info, '1080p'), { label: '720P', note: "1080P choisi : cette vidéo va jusqu’à 720p" });
  assert.equal(savedQuality(info, 'best').label, 'MAX');
  assert.equal(qualityName('4k'), '4K');
  setLanguage('en');
  assert.equal(qualityName('best'), 'BEST');
});

test('timeAgo in English and in French', () => {
  const ago = mins => new Date(Date.now() - mins * 60000).toISOString();
  assert.deepEqual([0, 5, 120, 3 * 1440].map(m => timeAgo(ago(m))), ['just now', '5m ago', '2h ago', '3d ago']);
  setLanguage('fr');
  assert.deepEqual([0, 5, 120, 3 * 1440].map(m => timeAgo(ago(m))), ["à l’instant", 'il y a 5 min', 'il y a 2 h', 'il y a 3 j']);
  setLanguage('en');
  assert.equal(timeAgo(null), '');
});

test('a clip being cut shows its time, not a size guessed from its first bytes', () => {
  const clip = { downloaded: 48, total: 0, clip_done: 12.4, clip_length: 30 };
  assert.equal(fmtAmount(clip), '0:12 / 0:30');
  assert.equal(fmtTotal(clip), '48 B');
  assert.equal(fmtAmount({ clip_length: 3600 }), '0:00 / 1:00:00');
  const file = { downloaded: 1024 * 1024, total: 31 * 1024 * 1024 };
  assert.equal(fmtAmount(file), '1.0 MB / 31.0 MB');
  assert.equal(fmtTotal(file), '31.0 MB');
  assert.equal(fmtAmount(null), '— / —');
  assert.equal(fmtTotal(null), '—');
});

test('fitCanvas resizes a canvas only when its size or the pixel ratio changed (#144)', () => {
  const calls = [];
  const ctx = {
    setTransform: (...a) => calls.push(['setTransform', ...a]),
    clearRect: (...a) => calls.push(['clearRect', ...a]),
  };
  // Setting width/height clears and reallocates a real canvas: count them
  let resizes = 0, width = 300, height = 150;
  const canvas = {
    get width() { return width; }, set width(v) { resizes++; width = Math.trunc(v); },
    get height() { return height; }, set height(v) { resizes++; height = Math.trunc(v); },
    getContext: () => ctx,
  };
  assert.equal(fitCanvas(canvas, 0, 28, 1), null);              // not measured yet: nothing drawn
  assert.equal(resizes, 0);
  assert.equal(fitCanvas(canvas, 180, 28, 1.25), ctx);
  assert.deepEqual([width, height, resizes], [225, 35, 2]);
  for (let i = 0; i < 50; i++) fitCanvas(canvas, 180, 28, 1.25);  // every speed sample
  assert.equal(resizes, 2);
  assert.deepEqual(calls.at(-2), ['setTransform', 1.25, 0, 0, 1.25, 0, 0]);
  assert.deepEqual(calls.at(-1), ['clearRect', 0, 0, 180, 28]);
  fitCanvas(canvas, 181, 28, 1.25);                               // a wider window
  fitCanvas(canvas, 181, 28, 2);                                  // another screen
  assert.deepEqual([width, height, resizes], [362, 56, 6]);
});

test('sizes, speeds, percentages, counts and dates in French (#232); English as it always was', () => {
  const all = () => [fmtBytes(0), fmtBytes(512), fmtBytes(6 * 1024 ** 3), fmtBytes(1.5 * 1024 ** 2), fmtSpeed(0), fmtSpeed(3e6),
    fmtPct(42), fmtPct(98.5), fmtPct(42, 1), fmtCount(1500), fmtCount(2e6)];
  assert.deepEqual(all(), ['0 B', '512 B', '6.0 GB', '1.5 MB', '0 B/s', '2.9 MB/s', '42%', '98.5%', '42.0%', '1.5K', '2M']);
  const noon = new Date(2026, 11, 22, 12).getTime(), english = fmtDate(noon);
  setLanguage('fr');
  try {
    assert.deepEqual(all().map(x => x.replace(/\u00a0/g, '~')),
      ['0 o', '512 o', '6,0 Go', '1,5 Mo', '0 o/s', '2,9 Mo/s', '42~%', '98,5~%', '42,0~%', '1,5~k', '2~M']);
    assert.deepEqual(fmtBytes(6 * 1024 ** 3).split(' '), ['6,0', 'Go']);        // some views split the number from its unit
    assert.equal(fmtDate(noon), '22/12/2026');                                    // the formatter follows the language
    assert.match(fmtTimestamp(noon), /^22\/12\/2026/);
  } finally { setLanguage('en'); }
  assert.equal(fmtDate(noon), english);
});

test("the names the server gives its jobs, in the app's language (#232)", () => {
  const labels = ['Sync — Lofi (Live) (2 playlist(s))', 'Sync — Lofi (1 playlist(s))', 'Library sync — Chill', 'Retry — https://x.y/z', 'Sync — a song', 'A song'];
  assert.deepEqual(labels.map(jobName), labels);
  assert.deepEqual([jobTypeName('feed'), jobTypeName('sync'), jobTypeName('other')], ['FEED', 'SYNC', 'OTHER']);
  setLanguage('fr');
  try {
    assert.deepEqual(labels.map(jobName), ['Synchro — Lofi (Live) (2 playlists)', 'Synchro — Lofi (1 playlist)', 'Synchro — Chill',
      'Nouvel essai — https://x.y/z', 'Sync — a song', 'A song']);
    assert.equal(jobTypeName('sync'), 'SYNCHRO');
  } finally { setLanguage('en'); }
});

test("a chart's days and a small percent sign follow the language", () => {
  assert.equal(fmtChartDay('2026-12-05'), '12-05');
  assert.equal(fmtChartDay('2026-12-05', '/'), '12/05');
  assert.equal(pctSign(), '%');
  setLanguage('fr');
  assert.equal(fmtChartDay('2026-12-05'), '05/12');
  assert.equal(fmtChartDay('2026-03-31', '/'), '31/03');
  assert.equal(pctSign(), '\u00a0%');
  setLanguage('en');
});
