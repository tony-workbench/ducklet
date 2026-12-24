// The learner's program beside the conversation. Each part's lines get its colour in the margin, and the lines
// being talked about light up: from the friend's question, and from what the learner says as they say it.

import { codePanel, markLines } from './code-panel.js';

const NAMES = /[A-Za-z_][A-Za-z0-9_]*/g;
const LINE = /\bline (\d+)/i;
// words of plain English (and Python's own) that say nothing about which line is meant
const COMMON = new Set(
  (
    'a i an and the is it if in of or to at as be by on so do no not we my me you for while def return else ' +
    'elif with from import this that then'
  ).split(' '),
);

export const namesIn = (text) => (text.match(NAMES) || []).filter((w) => !COMMON.has(w.toLowerCase()));

/** The line (from 1) that `text` is about: one it numbers, else the first with the latest name it uses; 0 for
 *  none. A pure function. */
export function lineMeant(text, lines) {
  const said = Number(LINE.exec(text.slice(-40))?.[1] || 0);
  if (said >= 1 && said <= lines.length) return said;
  for (const name of namesIn(text).slice(-6).reverse()) {
    const at = lines.findIndex((line) => namesIn(line).includes(name));
    if (at >= 0) return at + 1;
  }
  return 0;
}

/** `asked` gives the point being asked about, or undefined; `line` the friend's words on show. */
export function createCodeSide(lines, { map, asked, line }) {
  const panel = codePanel(lines.join('\n'));
  let heard = 0; // the line the learner is talking about now
  const side = {
    el: panel.el,
    draw() {
      const rows = [...panel.el.children];
      markLines(rows, map());
      if (heard) return;
      const said = Number(LINE.exec(line())?.[1] || 0);
      const range = said && rows[said - 1] ? [said, said] : asked()?.lines;
      panel.light(range?.[0] || 0);
      for (let n = (range?.[0] || 0) + 1; range && n <= range[1]; n++) rows[n - 1]?.classList.add('lit');
    },
    /** While the learner types or talks. */
    follow(text) {
      heard = lineMeant(text, lines);
      if (heard) panel.light(heard, 'lit-next');
      else side.draw();
    },
    /** A new line of the friend: the learner's words are no longer the latest. */
    newLine() {
      heard = 0;
      side.draw();
    },
  };
  return side;
}
