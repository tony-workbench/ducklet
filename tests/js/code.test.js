// The code screens' rules: colours, which line is meant, which sentence is to blame, the puzzle, the first test.

import './page.js';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { movedTo } from '../../src/ducklet/ui/code-help.js';
import { markLines } from '../../src/ducklet/ui/code-panel.js';
import { blamedLine, brief, sentences } from '../../src/ducklet/ui/code-stage.js';
import { nextStop } from '../../src/ducklet/ui/code-trace.js';
import { handTest } from '../../src/ducklet/ui/code-understand.js';
import { highlight } from '../../src/ducklet/ui/highlight.js';
import { lineMeant } from '../../src/ducklet/ui/session-code.js';
import { RECORDINGS } from './recordings.js';

test('colouring a program changes none of its text', () => {
  const program = ['def f(n):', '    """a', 'b""" # no', "    return len('x') + 1.5  # sum", '', 'f(3)'];
  const lines = highlight(program);
  assert.deepEqual(
    lines.map((pieces) => pieces.map(([, text]) => text).join('')),
    program,
  );
  assert.deepEqual(lines[0].slice(0, 3), [
    ['kw', 'def'],
    ['', ' '],
    ['fn', 'f'],
  ]);
  assert.equal(lines[2][0][0], 'str');
  assert.deepEqual(lines[2].at(-1), ['com', '# no']);
});

test('the line that is meant: a number, else the latest name', () => {
  const lines = ['total = 0', 'while n > 0:', '    total += n % 10'];
  assert.equal(lineMeant('look at line 2', lines), 2);
  assert.equal(lineMeant('then I add to total', lines), 1);
  assert.equal(lineMeant('line 9 is wrong', lines), 0);
  assert.equal(lineMeant('and the', lines), 0);
});

test('a line in two parts takes the worse one', () => {
  const rows = [{ dataset: {} }, { dataset: {} }];
  const marked = markLines(rows, [
    { lines: [1, 2], status: 'clear' },
    { lines: [2, 2], status: 'wrong' },
    { lines: null, status: 'vague' },
  ]);
  assert.equal(marked, 2);
  assert.deepEqual(
    rows.map((row) => row.dataset.status),
    ['clear', 'wrong'],
  );
});

test('the sentence that made the run go wrong is found word for word, else by shared words', () => {
  const plan = sentences('Start at zero. Add the last digit. Divide the number by ten.');
  assert.equal(plan.length, 3);
  assert.equal(blamedLine(plan, 'divide the number'), 2);
  assert.equal(blamedLine(plan, 'dividing number by ten'), 2);
  assert.equal(blamedLine(plan, 'something else'), -1);
  assert.equal(blamedLine(plan, ''), -1);
});

test('a bead shows a long value short', () => {
  assert.equal(brief('4.720000000000001'), '4.72');
  assert.equal(brief('472'), '472');
  assert.equal(brief('a'.repeat(30)).length, 18);
});

test('the friend stops at the next question not answered yet', () => {
  const stops = [{ at: 9 }, { at: 4 }, { at: 6 }];
  assert.deepEqual(nextStop(stops, new Set([1]), 2), { at: 6, n: 2 });
  assert.equal(nextStop(stops, new Set(), 9), null);
});

test('a puzzle line is put where it is dropped', () => {
  assert.deepEqual(movedTo(['a', 'b', 'c'], 'c', 'a'), ['c', 'a', 'b']);
  assert.deepEqual(movedTo(['a', 'b', 'c'], 'a', 'c'), ['b', 'c', 'a']);
});

test('the test worked by hand is one of the tests, in every recording', () => {
  for (const { items } of RECORDINGS) {
    const attempt = items.find((item) => item.x && /^\/code\/[^/]+$/.test(item.path) && item.method === 'GET').data;
    assert.ok(attempt.tests.includes(handTest(attempt)));
  }
});
