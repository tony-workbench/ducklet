// The recorded demo: everything a friend can say on the page has a recording in their voice.

import './page.js';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { test } from 'node:test';
import { tidy } from '../../src/ducklet/ui/dom.js';
import { sentences } from '../../src/ducklet/ui/speech.js';
import { RECORDINGS } from './recordings.js';

const DEMO = new URL('../../docs/demo/', import.meta.url);

/** What the page asks to say for one answer of the server (session-voice.js): the last line and the recap whole,
 *  every other line sentence by sentence after its opener. */
function asked({ line, opener, recap, cards = [] }) {
  const first = opener ? [opener] : [];
  if (!line?.text) return first;
  if (recap) return [tidy(line.text), recap, ...cards.map((card) => card.front)];
  return [...first, ...sentences(tidy(line.rest ?? line.text))];
}

test('every sentence a friend can say in the demo has a recording', () => {
  let said = 0;
  for (const { friend, hello, items, audio } of RECORDINGS) {
    const lines = [hello, ...items.filter((item) => item.x && item.data).flatMap((item) => asked(item.data))];
    said += lines.length;
    const missing = lines.filter((text) => !audio[friend][text] || !existsSync(new URL(audio[friend][text], DEMO)));
    assert.deepEqual([...new Set(missing)], [], friend);
  }
  assert.ok(said > 100, `${said} lines looked at`);
});
