// The skill map: how each skill went across every problem that uses it. A skill lights up only when a practice
// problem that uses it was solved again days later, on your own.

import { app, friendName, loadLessons } from './api.js';
import { h, trouble } from './dom.js';
import { backLine, linkButton } from './parts.js';
import { skills as words } from './strings-more.js';

const percent = ([n, of]) => (of ? Math.round((100 * n) / of) : null);

function levelOf(p) {
  if (p === null) return 'none';
  if (p >= 80) return 'good';
  return p >= 50 ? 'some' : 'low';
}

function bar(label, pair) {
  const p = percent(pair);
  return h(
    'div',
    { class: 'skill-bar' },
    h('span', { class: 'skill-label', text: label }),
    h(
      'span',
      { class: 'skill-track', role: 'img', 'aria-label': p === null ? words.notTried : words.percent(p) },
      h('i', { style: `width:${p ?? 0}%`, data: { level: levelOf(p) } }),
    ),
    h('span', { class: 'skill-num', text: words.ofPair(pair) }),
  );
}

const skillRow = (row) =>
  h(
    'li',
    { class: `skill${row.proven ? ' lit' : ''}` },
    h(
      'h2',
      { class: 'skill-name' },
      h('span', { class: 'skill-dot', 'aria-hidden': 'true' }),
      row.name,
      h('span', { class: 'skill-count', text: row.problems ? words.problems(row.problems) : '' }),
    ),
    h('p', { class: 'skill-proof', text: row.proven ? words.proven(row.proven) : words.notYet }),
    bar(words.tests, row.tests),
    bar(words.predictions, row.predictions),
  );

function rowsOf(rows) {
  if (!rows.length) {
    return [
      h('p', { class: 'lead', text: words.empty(friendName(app.friend)) }),
      h('p', { class: 'actions' }, linkButton({ href: '#home', text: words.pick })),
    ];
  }
  const lit = rows.filter((row) => row.proven).length;
  return [
    h('p', { class: 'skills-lit' }, h('span', { class: 'learned-n', text: String(lit) }), words.lit(rows.length)),
    h('p', { class: 'lead', text: words.lead }),
    h('ul', { class: 'skills' }, rows.map(skillRow)),
  ];
}

export async function skillScreen(view, _arg, ctx) {
  const r = await loadLessons();
  if (!ctx.alive()) return null;
  view.append(
    r.ok ? h('div', { class: 'page' }, backLine(), h('h1', { text: words.title }), rowsOf(app.skills)) : trouble(r),
  );
  return null;
}
