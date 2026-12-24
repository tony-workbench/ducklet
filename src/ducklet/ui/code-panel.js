// The learner's code as numbered, coloured lines, and the colours in its margin.

import { code as words } from './strings-code.js';
import { h, showsMore } from './dom.js';
import { highlight } from './highlight.js';

/** How a part stands, worst first: a line that belongs to several parts takes the worst one. */
export const RANK = { wrong: 0, vague: 1, unseen: 2, clear: 3 };

/** The code as lines; `light(n, kind)` lights one line. */
export function codePanel(code) {
  const pre = h(
    'pre',
    { class: 'code', 'aria-label': words.yourCode },
    highlight(code.split('\n')).map((parts) =>
      h(
        'div',
        { class: 'code-line' },
        h(
          'span',
          { class: 'code-text' },
          parts.length ? parts.map(([kind, text]) => (kind ? h('span', { class: `tok-${kind}`, text }) : text)) : ' ',
        ),
      ),
    ),
  );
  showsMore(pre);
  return {
    el: pre,
    light(n, kind = 'lit') {
      for (const row of pre.querySelectorAll('.lit, .lit-next, .lit-error')) {
        row.classList.remove('lit', 'lit-next', 'lit-error');
      }
      const lit = n ? pre.children[n - 1] : null;
      lit?.classList.add(kind);
      lit?.scrollIntoView({ block: 'nearest' });
    },
  };
}

/** Each code line gets the status of the part it belongs to; a line in several parts gets the worst one.
 *  `points` are rows with `lines` [first, last] and `status`. Returns how many lines were marked. */
export function markLines(rows, points) {
  const worst = new Map();
  for (const p of points || []) {
    if (!Array.isArray(p.lines) || !(p.status in RANK)) continue;
    for (let n = p.lines[0]; n <= p.lines[1]; n++) {
      if (!worst.has(n) || RANK[p.status] < RANK[worst.get(n)]) worst.set(n, p.status);
    }
  }
  rows.forEach((row, i) => {
    row.dataset.status = worst.get(i + 1) || '';
  });
  return [...worst.values()].filter((st) => st !== 'unseen').length;
}
