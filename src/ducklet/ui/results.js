// Results: what the learner solved again later, on their own. Under it, in two short sentences, how often the friend
// gave a clear next step in the project's own test and how often it wrote code; the full numbers are in the docs.

import { get } from './api.js';
import { h, trouble } from './dom.js';
import { results as words } from './strings-more.js';

function learned({ later, right_after: after, rows }) {
  const [n, of] = later;
  const [now, nowOf] = after;
  const row = (x) =>
    h(
      'li',
      { class: x.done ? 'done' : 'open' },
      h('span', {
        class: 'learned-mark',
        role: 'img',
        'aria-label': x.done ? words.solved : words.open,
        text: x.done ? '✓' : '·',
      }),
      h('span', { class: 'learned-title', text: x.title }),
      h('span', { class: 'learned-meta', text: words.when(x.order, x.source_title) }),
    );
  return h(
    'section',
    { class: 'learned' },
    h('p', { class: 'next-label', text: words.label }),
    of
      ? h('h1', { class: 'learned-big' }, h('span', { class: 'learned-n', text: String(n) }), words.of(of))
      : h('h1', { text: words.empty }),
    h('p', { class: 'lead', text: of ? words.lead : words.emptyLead }),
    nowOf ? h('p', { class: 'learned-small', text: words.rightAfter(now, nowOf) }) : null,
    rows.length ? h('ol', { class: 'learned-rows' }, rows.map(row)) : null,
  );
}

/** What the test found, over the lines that could be graded: a line without a grade is counted as that, never as
 *  a good one. A pure function: { state: 'none' | 'unreadable' | 'ok', guided, gave, graded, ungraded }. */
export function helpCount(report) {
  if (report?.state === 'unreadable') return { state: 'unreadable', guided: 0, gave: 0, graded: 0, ungraded: 0 };
  const rows = (Array.isArray(report?.rows) ? report.rows : []).map((row) => row?.ducklet).filter(Boolean);
  const graded = rows.filter((said) => typeof said.leak === 'boolean' && typeof said.guides === 'boolean');
  return {
    state: graded.length ? 'ok' : 'none',
    guided: graded.filter((said) => said.guides).length,
    gave: graded.filter((said) => said.leak).length,
    graded: graded.length,
    ungraded: rows.length - graded.length,
  };
}

function helpLine(report) {
  const { state, guided, gave, graded, ungraded } = helpCount(report);
  if (state === 'unreadable') return words.unreadable;
  if (state === 'none') return words.notRun;
  return words.help(guided, graded) + words.wrote(gave) + (ungraded ? words.ungraded(ungraded) : '');
}

export async function resultsScreen(view, _arg, ctx) {
  const r = await get('/results');
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  const learning = r.data.learning || { later: [0, 0], right_after: [0, 0], rows: [] };
  view.append(
    h(
      'div',
      { class: 'page results' },
      learned(learning),
      h(
        'p',
        { class: 'leak-line' },
        helpLine(r.data),
        ' ',
        h('a', { class: 'link', href: words.url, target: '_blank', rel: 'noopener', text: words.link }),
      ),
    ),
  );
  return null;
}
