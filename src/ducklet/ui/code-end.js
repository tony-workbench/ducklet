// The end of an Explain session on the learner's code: the code with its margin, the tests, the predictions, and
// the one place to look again.

import { friendName } from './api.js';
import { code as codeWords, end as words } from './strings-code.js';
import { points as pointWords } from './strings-session.js';
import { h, quoted, showsMore, tidy, withCode } from './dom.js';
import { codePanel, markLines, RANK } from './code-panel.js';
import { testRow } from './code-write.js';

const lookAgain = (lines) => {
  if (!lines) return '';
  return lines[0] === lines[1] ? words.lookLine(lines[0]) : words.lookLines(lines[0], lines[1]);
};

/** One conclusion and one place to look again: the weakest part with lines, else a wrong prediction. Returns
 *  the words and the line to light (0 for none). */
function conclude(a, points, nameOf) {
  const passed = a.tests.filter((t) => t.passed).length;
  const works = a.tests.length > 0 && passed === a.tests.length;
  const start = works ? words.works : words.passNow(passed, a.tests.length);
  const weakest = points.filter((p) => p.status !== 'clear').sort((x, y) => RANK[x.status] - RANK[y.status])[0];
  if (weakest) {
    const name = nameOf(weakest.id) || words.onePart;
    return { text: [words.understand(start, name, lookAgain(weakest.lines))], look: weakest.lines?.[0] || 0 };
  }
  const missed = a.predictions.find((p) => p.mark === 'wrong');
  if (missed) return { text: [words.surprised(start), ...withCode(missed.ask, missed.name), words.again], look: 0 };
  if (!a.predictions.some((p) => p.mark !== 'guess')) return { text: [words.predict(start)], look: 0 };
  return { text: [works ? words.all : words.allButTests(start)], look: 0 };
}

function marginKey() {
  const key = (status) => h('span', { data: { status }, text: pointWords[status] });
  return h('p', { class: 'margin-key', 'aria-label': words.margin }, key('clear'), key('vague'), key('wrong'));
}

function predictionRow(p) {
  const mark = p.mark === 'right' ? '✓' : p.mark === 'wrong' ? '✗' : '?';
  return h(
    'tr',
    { data: { mark: p.mark } },
    h('td', {}, withCode(tidy(p.ask), p.name)),
    h('td', { class: 'quote', text: quoted(p.said) }),
    h('td', {}, h('code', { text: p.answer })),
    h('td', { class: 'mark', 'aria-label': p.mark, text: mark }),
  );
}

function predictions(list) {
  if (!list.length) return null;
  const right = list.filter((p) => p.mark === 'right').length;
  const judged = list.filter((p) => p.mark !== 'guess').length;
  const head = h(
    'tr',
    {},
    [words.asked, words.youSaid, words.itWas].map((text) => h('th', { text })),
    h('th', { 'aria-label': words.rightOrWrong }),
  );
  return [
    h('h2', { class: 'pred-head', text: judged ? words.predictions(right, judged) : words.noPredictions }),
    showsMore(
      h(
        'div',
        { class: 'preds-wrap' },
        h('table', { class: 'preds' }, h('thead', {}, head), h('tbody', {}, list.map(predictionRow))),
      ),
    ),
  ];
}

function helpUsed(a, who) {
  const nudges = a.help.filter((x) => x.why);
  if (!nudges.length) return null;
  const text = words.steppedIn(
    who,
    nudges.length,
    nudges.some((x) => x.puzzle),
  );
  return h('p', { class: 'note', text });
}

/** `top` is the one conclusion and the place to look again; `body` the code with its coloured margin, the tests
 *  and the predictions. Both null for a session that is not about code. */
export function codeEnd(s) {
  const a = s.code_attempt;
  if (!a || !s.code) return { top: null, body: null };
  const panel = codePanel(s.code.lines.join('\n'));
  const byId = new Map(s.mastery.points.map((p) => [p.id, p]));
  const points = s.map.map((p) => ({ ...p, lines: p.lines || byId.get(p.id)?.lines }));
  const marked = markLines([...panel.el.children], points);
  const { text, look } = conclude(a, points, (id) => byId.get(id)?.name);
  if (look) panel.light(look, 'lit');
  const passed = a.tests.filter((t) => t.passed).length;
  const body = h(
    'section',
    { class: 'code-end' },
    h(
      'div',
      { class: 'code-end-grid' },
      h('div', {}, h('h2', { text: codeWords.yourCode }), panel.el, marked ? marginKey() : null),
      h(
        'div',
        {},
        h('h2', { text: words.tests(passed, a.tests.length) }),
        h(
          'ul',
          { class: 'tests compact' },
          a.tests.map((t) => testRow(t, t, { short: true })),
        ),
        helpUsed(a, friendName(s.friend)),
        predictions(a.predictions),
      ),
    ),
  );
  return { top: h('p', { class: 'code-conclusion' }, text), body };
}
