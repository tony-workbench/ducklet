// Step 4, Trace: your own code runs step by step; the friend stops to ask what comes next, then shows it.
//
// `t` is one trace on the page. `pending` is the question being asked, or null; `answered` holds the ones done.

import { post } from './api.js';
import { code as codeWords, trace as words } from './strings-code.js';
import { autoGrow, h, withCode } from './dom.js';
import { MAX_WORKING, over } from './limits.js';
import { button, setKind, working } from './parts.js';
import { common } from './strings.js';
import { big } from './code-parts.js';
import { codePanel } from './code-panel.js';
import { createTrace } from './trace.js';

const FACES = { right: ['warm', 'cheer'], wrong: ['confused', 'oops'] };
const MARKS = { right: '✓', wrong: '✗' };

/** The next question still unanswered ahead: Jump goes to it, never past it, so Explain is earned. */
export function nextStop(stops, answered, step) {
  return (
    stops
      .map((s, n) => ({ at: s.at, n }))
      .filter(({ at, n }) => !answered.has(n) && at > step)
      .sort((x, y) => x.at - y.at)[0] || null
  );
}

/** One button asks to be pressed at a time: "Show me" while a question is open, else "Next step"; the way on
 *  to Explain once every question is answered or the run was followed to its end. It stays when you step back. */
function drawButtons(t) {
  const { run, stops, answered } = t;
  const waits = t.pending !== null;
  const last = run.step >= run.count - 1;
  t.forward.disabled = last || waits;
  t.back.disabled = run.step <= 0;
  setKind(t.forward, waits || last ? 'secondary' : 'primary', 'small');
  t.toEnd.textContent = nextStop(stops, answered, run.step) ? words.toQuestion : words.toEnd;
  t.toEnd.hidden = waits || last;
  t.seen = t.seen || (run.count > 0 && ((stops.length > 0 && answered.size >= stops.length) || last));
  t.desk.place.statusAct.replaceChildren(...(t.seen && !waits ? [t.explain] : []));
}

/** The last step: the whole run, or what stopped it (an error, or too many steps to show). */
function atEnd(t) {
  const { data, desk } = t;
  const last = data.steps[data.steps.length - 1];
  if (data.stopped) desk.setStatus('fail', big(words.tooLong));
  else if (last?.event === 'error') {
    const why = data.error ? h('p', { class: 'status-sub', text: data.error }) : null;
    desk.setStatus('fail', big(words.stopped), why);
  } else desk.setStatus('pass', big(words.whole));
}

function move(t, dir) {
  if (t.pending !== null && dir > 0) return;
  const next = t.run.step + dir;
  const stop = t.stops.findIndex((s, n) => s.at === next && !t.answered.has(n));
  t.run.show(next);
  if (stop >= 0 && dir > 0) ask(t, stop);
  else if (dir > 0 && next >= t.run.count - 1) atEnd(t);
  else if (dir < 0 && !t.desk.place.status.classList.contains('ask')) t.desk.setStatus('todo', big(words.start));
  drawButtons(t);
}

function jump(t) {
  if (t.pending !== null) return;
  const ahead = nextStop(t.stops, t.answered, t.run.step);
  t.run.show(ahead ? ahead.at : t.run.count - 1);
  if (ahead) ask(t, ahead.n);
  else atEnd(t);
  drawButtons(t);
}

/** The friend's question is the big line at the top: while it waits the speech bubble steps aside, so the
 *  question is never on the screen twice. */
function ask(t, n) {
  const { desk, stops } = t;
  t.pending = n;
  t.forward.disabled = true;
  desk.place.side.classList.add('awaiting');
  const input = h('textarea', {
    class: 'say-box',
    rows: '1',
    placeholder: words.guess,
    'aria-label': words.prediction,
  });
  autoGrow(input, 120);
  const go = button({ type: 'submit', text: words.show });
  const form = h(
    'form',
    {
      class: 'say',
      onsubmit: (e) => {
        e.preventDefault();
        predict(t, n, input.value.trim(), go);
      },
    },
    input,
    go,
  );
  desk.setStatus(
    'ask',
    h('p', { class: 'status-label', text: words.asks(desk.who) }),
    big(...withCode(stops[n].ask, stops[n].name)),
    form,
  );
  desk.say(stops[n].ask, 'curious');
  input.focus({ preventScroll: true });
}

async function predict(t, n, said, go) {
  const { desk } = t;
  if (!said) return;
  const extra = over(said, MAX_WORKING);
  desk.fail(extra ? common.tooLong(extra) : '');
  if (extra) return;
  go.disabled = true;
  const restore = working(go, codeWords.checking);
  const my = desk.act;
  const res = await post(`/code/${desk.a.id}/predict`, { run: t.data.run, stop: n, said });
  if (my !== desk.act) return; // another test was picked meanwhile
  if (!res.ok) {
    go.disabled = false;
    restore();
    desk.fail(res.error, () => predict(t, n, said, go));
    return;
  }
  reveal(t, n, said, res.data);
}

const happened = (m) => {
  if (m.kind === 'error') return words.stoppedWith;
  if (m.kind === 'print') return words.printedIt;
  return m.kind === 'return' ? words.returned(m.name) : words.became(m.name);
};

function reveal(t, n, said, m) {
  const { desk } = t;
  t.answered.add(n);
  t.pending = null;
  t.run.show(t.stops[n].reveal);
  desk.setStatus(
    `reveal ${m.mark}`,
    big(h('span', { class: 'mark', text: MARKS[m.mark] || '?' }), happened(m), h('code', { text: m.answer })),
    h('p', { class: 'status-sub', text: words.youSaid(m.prediction ?? said) }),
  );
  desk.place.side.classList.remove('awaiting');
  drawButtons(t);
  // the form is gone: focus the next thing
  (desk.place.statusAct.firstElementChild || t.forward).focus({ preventScroll: true });
  desk.say(m.said, ...(FACES[m.mark] || ['curious', '']));
}

function layTrace(desk, data) {
  const panel = codePanel(desk.a.code);
  const holder = h('div', { class: 'trace-holder' });
  const t = { desk, data, stops: data.stops, answered: new Set(), pending: null, seen: false };
  t.run = createTrace(holder, data, {
    onShow: (_, s) => panel.light(s.line, s.event === 'error' ? 'lit-error' : 'lit'),
  });
  t.explain = button({ text: words.explain(desk.who), onclick: () => desk.open.explain() });
  t.back = button({ kind: 'secondary', size: 'small', text: words.back, onclick: () => move(t, -1) });
  t.forward = button({ size: 'small', text: words.forward, onclick: () => move(t, 1) });
  t.toEnd = h('button', { type: 'button', class: 'link', onclick: () => jump(t) });
  const picker = h(
    'select',
    { class: 'trace-test', id: 'trace-test', onchange: () => desk.open.trace(Number(picker.value)) },
    desk.a.tests.map((x, n) => h('option', { value: String(n), selected: x.name === data.test.name, text: x.name })),
  );
  t.code = h(
    'section',
    { class: 'panel trace-code', 'aria-label': codeWords.yourCode },
    h('div', { class: 'panel-bar' }, h('label', { class: 'panel-title', for: picker.id, text: words.test }), picker),
    panel.el,
    h('div', { class: 'trace-nav' }, t.back, t.forward, t.toEnd),
  );
  t.stage = h('section', { class: 'trace-stage', 'aria-label': words.holds }, holder);
  return t;
}

export async function showTrace(desk, test = 0) {
  const { a, friend, place } = desk;
  desk.header('trace');
  place.statusAct.replaceChildren();
  desk.setStatus('todo', big(words.start));
  const my = ++desk.act; // the write step's line and voice end here
  place.lineText.textContent = '';
  place.side.className = 'code-side trace-side';
  friend.setMood('thinking');
  const res = await post(`/code/${a.id}/trace`, { test });
  if (desk.act !== my) return;
  if (!res.ok) {
    desk.setStatus('fail', big(words.failed));
    desk.fail(res.error, () => showTrace(desk, test));
    return;
  }
  const t = layTrace(desk, res.data);
  place.side.classList.remove('awaiting');
  place.sideSlot.replaceChildren();
  place.work.className = 'code-work trace trace-view';
  place.work.replaceChildren(t.code, t.stage, place.side);
  t.run.show(0);
  const first = t.stops.findIndex((s) => s.at === 0);
  if (first >= 0) ask(t, first);
  drawButtons(t);
  if (!res.data.steps.length) {
    desk.setStatus('fail', big(res.data.error || words.nothing));
    friend.setMood('confused');
  } else if (t.run.count === 1 && t.pending === null) atEnd(t); // a one-step run is already at its end
}
