// The rules behind the Results, Settings, Cards and Summary screens.

import './page.js';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { echoes } from '../../src/ducklet/ui/cards.js';
import { langOf } from '../../src/ducklet/ui/dom.js';
import { talkOrder } from '../../src/ducklet/ui/friend.js';
import { helpCount } from '../../src/ducklet/ui/results.js';
import { called } from '../../src/ducklet/ui/session-parts.js';
import { nextValue } from '../../src/ducklet/ui/settings-ai.js';
import { groupParts } from '../../src/ducklet/ui/summary-parts.js';

const row = (leak, guides = true) => ({ ducklet: { line: 'x', leak, guides } });

test('a line that was not graded is never counted as a clean one', () => {
  const found = helpCount({
    rows: [row(false, false), row(true), row(null), row(false, null), { plain: { leak: true } }],
  });
  assert.deepEqual(found, { state: 'ok', guided: 1, gave: 1, graded: 2, ungraded: 2 });
});

test('no report, a broken report and nothing graded are three different things to say', () => {
  assert.equal(helpCount({ rows: [] }).state, 'none');
  assert.equal(helpCount({ rows: [row(null)] }).state, 'none');
  assert.equal(helpCount({ state: 'unreadable', rows: [] }).state, 'unreadable');
  assert.equal(helpCount(null).state, 'none');
});

test('the published report is counted as its own summary says', () => {
  const report = JSON.parse(readFileSync(new URL('../../results/claude/leak-report.json', import.meta.url), 'utf-8'));
  assert.equal(helpCount(report).gave, report.leaks.ducklet);
  assert.equal(helpCount(report).guided, report.guides.ducklet);
});

test('a new service brings its usual address, and leaves one typed by hand', () => {
  const suggested = { a: { base_url: 'https://a' }, b: { base_url: 'https://b' } };
  assert.equal(nextValue('https://a', 'base_url', 'b', suggested), 'https://b');
  assert.equal(nextValue('', 'base_url', 'b', suggested), 'https://b');
  assert.equal(nextValue('http://localhost:1', 'base_url', 'b', suggested), 'http://localhost:1');
  assert.equal(nextValue('https://a', 'base_url', 'none', suggested), '');
});

test('a card that quotes the words does not show them a second time', () => {
  assert.equal(echoes('You said "it adds the digit". Why?', 'It adds the digit, then drops it.'), true);
  assert.equal(echoes('What does the loop do?', 'It adds the digit.'), false);
});

test('a point is not named before it is clear', () => {
  const point = { name: 'Modulo gives the last digit', quote: 'it takes one off', status: 'vague' };
  assert.equal(called(point).name, undefined);
  assert.match(called(point).said, /it takes one off/);
  assert.equal(called({ ...point, status: 'clear' }).name, point.name);
  assert.equal(called(point, true).name, point.name);
  assert.deepEqual(called({ ...point, status: 'unseen' }), {});
});

test('the friend never repeats a talking clip straight away', () => {
  const next = talkOrder();
  let before = '';
  for (let i = 0; i < 40; i += 1) {
    const clip = next('confused');
    assert.notEqual(clip, before);
    before = clip;
  }
});

test('parts explained in one turn share a row, the weakest first', () => {
  const mastery = {
    points: [
      { id: 'a', status: 'clear', quote: 'the total starts at zero' },
      { id: 'b', status: 'clear', quote: 'the total starts at zero' },
      { id: 'c', status: 'wrong', quote: 'it stops at one' },
    ],
    turns: [],
    delivery: [],
  };
  const log = [
    { who: 'you', turn: 1, text: 'So the total starts at zero.' },
    { who: 'you', turn: 2, text: 'And it stops at one.' },
  ];
  const rows = groupParts(mastery, log);
  assert.deepEqual(
    rows.map((r) => r.parts.map((p) => p.id)),
    [['c'], ['a', 'b']],
  );
});

test('the page says which language a text is in, and leaves English alone', () => {
  assert.deepEqual(['The total is 3.', '\u603b\u6570', '\u5408\u8a08\u306f', '\ud569\uacc4'].map(langOf), [
    '',
    'zh',
    'ja',
    'ko',
  ]);
});
