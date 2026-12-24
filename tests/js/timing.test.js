// Speech timings: pauses, the friend's reactions, sentences cut for the voice and for the replay.

import './page.js';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findPauses, fromWords } from '../../src/ducklet/ui/delivery.js';
import { PAUSE_MS as DEMO_PAUSE_MS } from '../../src/ducklet/ui/demo.js';
import { alignSentences } from '../../src/ducklet/ui/replay.js';
import { GAP_MS, PAUSE_MS, SPEECH_MS, reactionTimes } from '../../src/ducklet/ui/reactions.js';
import { sentences } from '../../src/ducklet/ui/speech.js';
import { stretches } from '../../src/ducklet/ui/summary-parts.js';

const level = (value, frames) => Array.from({ length: frames }, () => value);

// check_demo.py waits up to 20 s for an answer, for slow computers, so it would not notice a slow demo
test('the recorded demo answers within two seconds', () => {
  assert.ok(DEMO_PAUSE_MS > 0 && DEMO_PAUSE_MS <= 2000, `${DEMO_PAUSE_MS} ms`);
});

test('a silence inside the speech is a pause, before and after it is not', () => {
  const levels = [...level(0, 10), ...level(0.2, 20), ...level(0, 10), ...level(0.2, 20), ...level(0, 30)];
  assert.deepEqual(findPauses(levels, 50), { speaking_ms: 2500, pauses: [{ start_ms: 1000, length_ms: 500 }] });
});

test('a short silence, a click and pure noise are nothing', () => {
  assert.deepEqual(findPauses([...level(0.2, 10), ...level(0, 5), ...level(0.2, 10)], 50).pauses, []);
  assert.equal(findPauses([...level(0.2, 10), ...level(0, 20), 0.2], 50).speaking_ms, 500);
  assert.equal(findPauses(level(0.005, 40)).speaking_ms, 0);
  assert.equal(findPauses(null).speaking_ms, 0);
});

test('word times give the same shape, and no word times give nothing', () => {
  const words = [
    { word: 'so', start: 1, end: 1.4 },
    { word: 'then', start: 2.4, end: 3 },
  ];
  assert.deepEqual(fromWords(words), { speaking_ms: 2000, pauses: [{ start_ms: 400, length_ms: 1000 }] });
  assert.equal(fromWords([{ word: 'x', start: 'a' }]), null);
});

test('the friend reacts once in a pause after enough speech, and not again too soon', () => {
  const thought = [...level(0.2, 30), ...level(0, 20)];
  assert.deepEqual(reactionTimes([...thought, ...thought]), [2050]);
  assert.deepEqual(reactionTimes([...level(0.2, 5), ...level(0, 20)]), []);
});

test('a line is voiced sentence by sentence, a short piece with the next one', () => {
  assert.deepEqual(sentences('Oh. So you add the last digit first? And then what happens to it?'), [
    'Oh. So you add the last digit first?',
    'And then what happens to it?',
  ]);
  assert.deepEqual(sentences(''), []);
  const chinese = '\u7b49\u4e0b\u3002\u6700\u540e\u4e00\u4f4d\u53bb\u54ea\u91cc\u4e86\uff1f'; // "Wait. Where did the last digit go?"
  assert.deepEqual(sentences(chinese), [chinese.replace('\u3002', '\u3002 ')]); // joined with a space, as it has always been voiced
});

test('the replay finds each sentence in the recording, or says it does not know', () => {
  const times = ['Add', 'it.', 'Then', 'drop', 'it.'].map((word, i) => ({ word, start: i, end: i + 0.5 }));
  const [first, second] = alignSentences('Add it. Then drop it.', times);
  assert.deepEqual([first.start, first.end], [0, 1.5]);
  assert.deepEqual([second.start, second.end, second.pause_ms], [2, 4.5, 500]);
  assert.equal(alignSentences('Add it.', null)[0].start, null);
});

test('a spoken turn is drawn as stretches that add up to its length', () => {
  const parts = stretches(3000, [{ start_ms: 1000, length_ms: 500 }]);
  assert.deepEqual(parts, [
    ['speech', 1000],
    ['pause', 500],
    ['speech', 1500],
  ]);
  assert.deepEqual(stretches(1000, [{ start_ms: 5000, length_ms: 10 }]), [['speech', 1000]]);
});

// Rows of loudness readings, 50 ms each: [frames, level] pairs. S is speech, Q the noise of a room.
const row = (...parts) => parts.flatMap(([frames, value]) => level(value, frames));
const S = 0.2;
const Q = 0.001;
const pauses = (...pairs) => pairs.map(([start_ms, length_ms]) => ({ start_ms, length_ms }));

test('pauses are found in quiet, loud and broken recordings alike', () => {
  const cases = [
    [[[]], 0, []],
    [[row([100, Q])], 0, []],
    [[row([40, S])], 2000, []],
    [[row([20, S]), 0], 0, []],
    [[row([10, Q], [20, S], [50, Q], [20, S], [44, Q], [20, S], [10, Q])], 7700, pauses([1000, 2500], [4500, 2200])],
    [[row([20, S], [5, Q], [20, S])], 2250, []], // 250 ms is the gap between two words
    [[row([20, S], [6, Q], [20, S])], 2300, pauses([1000, 300])],
    [[row([20, S], [20, Q], [1, S], [20, Q], [20, S])], 4050, pauses([1000, 2050])], // a click splits nothing
    [[row([1, S], [40, Q], [20, S])], 1000, []], // nor does it start the speaking time
    [[row([20, 0.02], [40, 0.0005], [20, 0.02])], 4000, pauses([1000, 2000])], // a quiet microphone
    [[row([20, 0.5], [40, 0.03], [20, 0.5])], 4000, pauses([1000, 2000])], // a noisy room
    [[row([10, S], [10, Q], [10, S]), 100], 3000, pauses([1000, 1000])],
    [[row([20, S], [20, Q], [20, S]), 50, 2000], 3000, []],
    [[[NaN, -1, undefined, 'x', ...row([20, S], [20, Q], [20, S])]], 3000, pauses([1000, 1000])],
  ];
  for (const [args, speaking_ms, found] of cases) assert.deepEqual(findPauses(...args), { speaking_ms, pauses: found });
});

test('word times: small gaps are not pauses, and the order does not matter', () => {
  const w = (word, start, end) => ({ word, start, end });
  assert.equal(fromWords([]), null);
  assert.equal(fromWords([{ word: 'x' }, w('y', 2, 1)]), null);
  const flowing = [w('it', 0.5, 0.7), w('drops', 0.8, 1.2), w('units', 1.3, 1.8)];
  assert.deepEqual(fromWords(flowing), { speaking_ms: 1300, pauses: [] });
  const paused = [w('at', 1, 1.2), w('test', 1.3, 1.6), w('time', 4.1, 4.5), w('uh', 4.8, 5)];
  assert.deepEqual(fromWords(paused), { speaking_ms: 4000, pauses: pauses([600, 2500], [3500, 300]) });
  const turned = [w('b', 3, 3.5), w('a', 0, 0.5)];
  assert.deepEqual(fromWords(turned), { speaking_ms: 3500, pauses: pauses([500, 2500]) });
});

test('the moments the friend reacts', () => {
  assert.deepEqual([PAUSE_MS, SPEECH_MS, GAP_MS], [550, 1200, 6000]);
  const cases = [
    [null, []],
    [row([200, Q]), []],
    [row([120, S]), []],
    [row([40, S], [200, Q]), [2550]], // one reaction for a long silence
    [row([20, S], [5, Q], [20, S], [5, Q], [20, S]), []],
    [row([10, S], [40, Q]), []], // half a second of speech is not a thought
    [
      row(
        ...Array.from({ length: 4 }, () => [
          [40, S],
          [20, Q],
        ]).flat(),
      ),
      [2550, 8550],
    ], // a pause every 3 s
    [row([40, S], [20, Q], [40, S], [100, Q]), [2550]], // the gap runs out deep in a silence
    [row([1, S], [40, Q], [40, S], [1, Q], [1, S], [40, Q]), [4650]],
    [row([40, 0.02], [40, 0.0005]), [2550]],
    [[NaN, -1, undefined, 'x', ...row([40, S], [40, Q])], [2750]],
  ];
  for (const [levels, want] of cases) assert.deepEqual(reactionTimes(levels), want);
  assert.deepEqual(reactionTimes(row([20, S], [20, Q]), 100), [2600]);
});

test('sentences: closing marks, a line without an end, and a replay cut', () => {
  assert.deepEqual(sentences('Hi!'), ['Hi!']);
  assert.deepEqual(sentences('No full stop here'), ['No full stop here']);
  const texts = alignSentences('One. Two? Three\u2026 four', null).map((s) => s.text);
  assert.deepEqual(texts, ['One.', 'Two?', 'Three\u2026', 'four']);
});
