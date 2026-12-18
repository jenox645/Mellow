// node --test tests/js — polls and clocks that stop while the window is hidden (#144)
import { test, mock } from 'node:test';
import assert from 'node:assert/strict';

import { everyWhileVisible } from '../../gui/lib/hooks.js';

// A document whose visibility the test sets
function fakeDocument(hidden = false) {
  const listeners = new Set();
  return {
    hidden,
    addEventListener: (type, fn) => { if (type === 'visibilitychange') listeners.add(fn); },
    removeEventListener: (type, fn) => { if (type === 'visibilitychange') listeners.delete(fn); },
    setHidden(value) { this.hidden = value; for (const fn of listeners) fn(); },
    listeners,
  };
}

function withClock(t) {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  t.after(() => mock.timers.reset());
}

// mock.timers.tick() doesn't run a timer set by one it ran: time moves in steps
function advance(ms, step = 250) {
  for (let left = ms; left > 0; left -= step) mock.timers.tick(Math.min(step, left));
}

test('runs every interval while the page is visible', (t) => {
  withClock(t);
  const doc = fakeDocument();
  let calls = 0;
  const stop = everyWhileVisible(() => { calls += 1; }, 1000, doc);
  advance(999);
  assert.equal(calls, 0, 'not at once: the caller has run it already');
  advance(1);
  assert.equal(calls, 1);
  advance(5000);
  assert.equal(calls, 6);
  stop();
  advance(5000);
  assert.equal(calls, 6, 'stopped');
  assert.equal(doc.listeners.size, 0, 'its listener is removed');
});

test('nothing runs while hidden, and a missed turn runs as soon as it is shown again', (t) => {
  withClock(t);
  const doc = fakeDocument();
  let calls = 0;
  everyWhileVisible(() => { calls += 1; }, 30_000, doc);
  advance(30_000);
  assert.equal(calls, 1);
  doc.setHidden(true);
  advance(10 * 60_000);
  assert.equal(calls, 1, 'ten minutes hidden: no poll');
  doc.setHidden(false);
  assert.equal(calls, 1, 'not inside the event handler');
  mock.timers.tick(0);
  assert.equal(calls, 2, 'shown again: polls at once');
  advance(30_000);
  assert.equal(calls, 3, 'then every interval again');
});

test('hidden for less than an interval, the next turn keeps its time', (t) => {
  withClock(t);
  const doc = fakeDocument();
  let calls = 0;
  everyWhileVisible(() => { calls += 1; }, 30_000, doc);
  advance(10_000);
  doc.setHidden(true);
  advance(5_000);
  doc.setHidden(false);
  advance(14_999);
  assert.equal(calls, 0, 'not early');
  advance(1);
  assert.equal(calls, 1, 'at 30 s, as if it had never been hidden');
});

test('started hidden (a window opened minimised), it waits to be shown', (t) => {
  withClock(t);
  const doc = fakeDocument(true);
  let calls = 0;
  everyWhileVisible(() => { calls += 1; }, 1000, doc);
  advance(10_000);
  assert.equal(calls, 0);
  doc.setHidden(false);
  mock.timers.tick(0);
  assert.equal(calls, 1);
});

test('a visibilitychange that changes nothing schedules no second timer', (t) => {
  withClock(t);
  const doc = fakeDocument();
  let calls = 0;
  everyWhileVisible(() => { calls += 1; }, 1000, doc);
  doc.setHidden(false);
  doc.setHidden(false);
  advance(1000);
  assert.equal(calls, 1, 'one turn, not three');
});
