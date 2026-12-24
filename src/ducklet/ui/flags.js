// "Too much": the learner flags a line of the friend that gave too much away. And the summary's list of the hints.

import { post } from './api.js';
import { h } from './dom.js';
import { withTip } from './parts.js';
import { replay as words, summary as summaryWords } from './strings-session.js';

const flags = new Map(); // session id -> Set of flagged places in its log

/** The flagged lines of a session as this page knows them; a session from the server brings its own list. */
function flagsOf(s) {
  if (!flags.has(s.id)) flags.set(s.id, new Set());
  const set = flags.get(s.id);
  if (Array.isArray(s.flagged)) {
    set.clear();
    s.flagged.forEach((i) => set.add(i));
    delete s.flagged; // taken once: later presses are newer than this list
  }
  return set;
}

/** A small flag on a line of the friend, named by its place in the session's log: one press says "that gave too
 *  much", a second takes it back. `worded` puts the two words beside the drawing; without them a hint names it. */
export function flagButton(s, index, { worded = false } = {}) {
  const set = flagsOf(s);
  const button = h(
    'button',
    {
      type: 'button',
      class: worded ? 'flag worded' : 'flag',
      'aria-label': words.gaveTooMuch,
      'aria-pressed': String(set.has(index)),
    },
    h('i', { class: 'flag-icon', 'aria-hidden': 'true' }),
    worded ? h('span', { text: words.tooMuch }) : null,
  );
  button.addEventListener('click', async () => {
    button.disabled = true;
    const r = await post(`/sessions/${s.id}/flag`, { index });
    button.disabled = false;
    if (!r.ok) return;
    set.clear();
    (r.data.flagged || []).forEach((i) => set.add(i));
    button.setAttribute('aria-pressed', String(set.has(index)));
  });
  return worded ? button : withTip(button, words.gaveTooMuch, 'left');
}

/** Each line the friend said as help, with its step and a flag. Absent when no help was asked for. */
export function hintsBlock(s) {
  const lines = s.log
    .map((entry, i) => ({ entry, i, before: s.log[i - 1] }))
    .filter(({ entry, before }) => entry.who === 'friend' && before?.who === 'hint');
  if (!lines.length) return null;
  const row = ({ entry, i, before }, n) =>
    h(
      'li',
      { style: `--n:${n}` },
      h(
        'span',
        { class: 'steps', role: 'img', 'aria-label': summaryWords.helpLevel(before.level) },
        [1, 2, 3, 4].map((step) => h('i', { class: step <= before.level ? 'used' : '' })),
      ),
      h('span', { class: 'hints-line', text: entry.text }),
      flagButton(s, i, { worded: true }),
    );
  return h(
    'section',
    { class: 'hints-got' },
    h('h2', { text: summaryWords.hints }),
    h('ul', { class: 'hints-list' }, lines.map(row)),
  );
}
