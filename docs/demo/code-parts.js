// Pieces that several steps of a problem show.

import { code as words } from './strings-code.js';
import { h } from './dom.js';

/** The big line's text. */
export const big = (...kids) => h('p', { class: 'status-text' }, ...kids);

/** The problem in one line, its first sentence, that opens to the whole of it. */
export function problemLine(a) {
  const first = String(a.problem || '').split(/(?<=[.!?])\s+/)[0] || '';
  return h(
    'details',
    { class: 'problem-mini' },
    h(
      'summary',
      {},
      h('span', { class: 'problem-label', text: words.problem }),
      h('span', { class: 'problem-first', text: first }),
    ),
    h('p', { class: 'problem-text', text: a.problem }),
  );
}
