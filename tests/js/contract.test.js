// What the page and the server must agree on: limits, the shape of the answers, the words.

import './page.js';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import * as limits from '../../src/ducklet/ui/limits.js';
import { missing } from '../../src/ducklet/ui/shapes.js';
import { RECORDINGS } from './recordings.js';

const python = readFileSync(new URL('../../src/ducklet/limits.py', import.meta.url), 'utf-8');

test('every limit of the page is the limit of the server', () => {
  const names = Object.keys(limits).filter((name) => name === name.toUpperCase());
  assert.ok(names.length >= 9);
  for (const name of names) {
    const found = new RegExp(`^${name} = ([\\d_]+)`, 'm').exec(python);
    assert.ok(found, `${name} is not in limits.py`);
    assert.equal(limits[name], Number(found[1].replaceAll('_', '')), name);
  }
});

test('a text is measured in characters as the server counts them', () => {
  assert.equal(limits.over('abc', 3), 0);
  assert.equal(limits.over('abcd', 3), 1);
  assert.equal(limits.over('🦆🦆', 2), 0);
  assert.equal(limits.over(null, 2), 0);
});

test('every recorded answer has the shape the page asks for', () => {
  for (const { items, friend } of RECORDINGS) {
    for (const item of items.filter((x) => x.x && x.status < 300)) {
      assert.equal(missing(item.method, item.path, item.data), '', `${friend}: ${item.method} ${item.path}`);
    }
  }
});

test('every address the page asks has the shape of its answer', () => {
  const folder = new URL('../../src/ducklet/ui/', import.meta.url);
  const calls = readdirSync(folder)
    .filter((name) => name.endsWith('.js'))
    .flatMap((name) => [
      ...readFileSync(new URL(name, folder), 'utf-8').matchAll(/\b(get|post|send)\((['`])(\/.*?)\2/g),
    ])
    .map(([, how, , path]) => [how === 'get' ? 'GET' : 'POST', path.replace(/\$\{what\}/, 'plan')]);
  assert.ok(calls.length >= 20, `only ${calls.length} calls found`);
  const asked = ['understand', 'plan', 'run', 'help', 'probe', 'explain'].map((what) => ['POST', `/code/c-1/${what}`]);
  for (const [method, path] of [...calls, ...asked]) {
    assert.notEqual(missing(method, path.replace(/\$\{.*?\}/g, 'x'), {}), 'route', `${method} ${path}`);
  }
});

test('an answer of another shape and an address nobody knows are named', () => {
  assert.equal(missing('GET', '/lessons', { lessons: {}, friends: {} }), 'lessons');
  assert.equal(missing('GET', '/lessons', '<html>'), 'body');
  assert.equal(missing('GET', '/other', {}), 'route');
});
