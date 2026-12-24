// Step 2, Plan: the plan in plain words. The friend acts it out and the stage shows how the run went.
//
// `p` is this step on the page, and `desk.planned` the one drawn last. The learner may leave and come back while
// the friend is at it: an answer is drawn on the step as it stands then, or only kept when another step is open.

import { get } from './api.js';
import { code as codeWords, plan as words } from './strings-code.js';
import { common } from './strings.js';
import { h } from './dom.js';
import { MAX_PLAN, over } from './limits.js';
import { button, thinkingDots } from './parts.js';
import { big, problemLine } from './code-parts.js';
import { actStage, placeTags, script } from './code-stage.js';
import { talkBox } from './code-talk.js';

/** The Plan step on the page now, or null while another step is. */
const onPage = (desk) => (desk.planned?.box.isConnected ? desk.planned : null);

const passes = (results) => results.length > 0 && results.every((r) => r.passed);

/** Help that came on the plan: one plan said plainly. */
const toldCard = (told) =>
  h(
    'aside',
    { class: 'card-help told' },
    h('p', { class: 'hint-title', text: words.told }),
    h(
      'ol',
      {},
      told.map((text) => h('li', { text })),
    ),
    h('p', { class: 'hint-note', text: words.toldNote }),
  );

/** A worked example of the same kind: what it does and which lines do each step. */
function exampleCard(ex) {
  const lines = ex.code.split('\n');
  const step = (st) =>
    h(
      'li',
      {},
      h('span', { class: 'step-label', text: st.label }),
      h('code', {
        class: 'step-code',
        text: lines
          .slice(st.lines[0] - 1, st.lines[1])
          .map((l) => l.trim())
          .join('  '),
      }),
    );
  return h(
    'aside',
    { class: 'card-help example' },
    h('p', { class: 'hint-title', text: words.example }),
    h('p', { class: 'example-problem', text: ex.problem }),
    h('ol', { class: 'example-steps' }, ex.steps.map(step)),
    h(
      'p',
      { class: 'example-run' },
      h('code', { text: ex.call.replace(/^print\((.*)\)$/, '$1') }),
      words.exampleGives,
      h('code', { text: ex.output }),
    ),
  );
}

/** The one big line: how the friend's run went; the next step sits at its end. */
function drawStatus(p) {
  const { desk } = p;
  const { a, who } = desk;
  desk.place.statusAct.replaceChildren(...(a.plan_ok && !desk.acting ? [p.next] : []));
  const results = a.plan_results || [];
  const n = results.length;
  const wrong = results.filter((r) => !r.passed).length;
  if (desk.acting || !a.plan) desk.setStatus('');
  else if (a.act && n && !wrong) desk.setStatus('pass', big(words.passes(who, n)));
  else if (a.act && n) desk.setStatus('fail', big(words.fails(who, wrong, n)));
  else if (a.plan_ok) desk.setStatus('pass', big(words.ready));
  else if (a.act) desk.setStatus('fail', big(words.wentWrong(who)));
  else desk.setStatus('fail', big(words.lost(who)), h('p', { class: 'status-sub', text: words.asSteps }));
}

/** The stage is there only while the friend acts it out and when there is a run to show; otherwise it folds
 *  away and the plan box is the page. */
function drawStage(p) {
  const { a, acting, who } = p.desk;
  if (acting) {
    p.stage.replaceChildren(h('div', { class: 'stage empty' }, thinkingDots(words.acting(who), { seen: true }).el));
  } else {
    p.stage.replaceChildren(...(a.act ? [actStage(a.act, who, a.plan_results || [])] : []));
    placeTags(p.stage);
  }
  drawStatus(p);
}

/** Once acted out, the plan reads as a script with the words that went wrong marked; Change opens it again. */
function drawScript(p) {
  const { a } = p.desk;
  p.script.replaceChildren(script(a.plan, a.plan_ok ? '' : a.act?.blame), p.change);
}

function editing(p, on) {
  p.form.hidden = !on;
  p.script.hidden = on;
  if (on) p.box.focus({ preventScroll: true });
}

function took(p, entry) {
  if (entry.told) p.cards.replaceChildren(toldCard(entry.told));
  if (entry.trouble) p.desk.fail(entry.trouble);
  if (entry.step === 3 && p.desk.a.example === null) refreshExample(p);
}

/** The learner said something: the friend answers, maybe with a card. Resolves to whether it got through. */
async function askHelp(desk, message, again) {
  const { a, friend } = desk;
  friend.setMood('thinking');
  const res = await desk.ask('help', { code: a.code, message, idle: false });
  if (res.ok) a.help.push(res.data);
  const p = onPage(desk);
  if (!p) return res.ok;
  if (!res.ok) {
    friend.setMood('sorry');
    desk.fail(res.error, again);
    return false;
  }
  took(p, res.data);
  desk.say(res.data.text, 'curious');
  return true;
}

async function refreshExample(p) {
  const { a } = p.desk;
  const r = await get(`/code/${a.id}`);
  if (!r.ok || !r.data.example) return;
  a.example = r.data.example;
  p.cards.prepend(exampleCard(a.example));
}

async function actOut(p) {
  const { desk } = p;
  const { friend } = desk;
  const text = p.box.value.trim();
  if (!text) return;
  const extra = over(text, MAX_PLAN);
  desk.fail(extra ? common.tooLong(extra) : '');
  if (extra || desk.inLine('plan', p.go, () => actOut(p))) return;
  p.go.disabled = true;
  friend.setMood('thinking');
  desk.acting = text;
  drawStage(p);
  const res = await desk.ask('plan', { plan: text });
  desk.acting = '';
  if (res.ok) keep(desk.a, text, res.data);
  const now = onPage(desk);
  if (!now) return;
  now.go.disabled = false;
  if (!res.ok) {
    friend.setMood('sorry');
    drawStage(now);
    desk.fail(res.error, () => actOut(now));
    return;
  }
  planIn(now, res.data);
}

function keep(a, text, m) {
  Object.assign(a, { plan: text, act: m.act, plan_ok: m.done, plan_results: m.results, said: m.said });
  if (m.done) a.step = 'write';
  if (m.help) a.help.push(m.help);
}

/** The run is in: the stage, the script and what the friend says of it. */
function planIn(p, m) {
  const { desk } = p;
  const { a } = desk;
  if (m.done) desk.header('plan');
  drawStage(p);
  drawScript(p);
  editing(p, !a.act && !m.done); // nothing acted out: the words stay open to say again
  if (m.done) p.next.focus({ preventScroll: true });
  if (m.help) took(p, m.help);
  // the face follows the run: a run that goes wrong is a puzzled look, never a laugh
  const mood = m.done || passes(m.results || []) ? 'warm' : a.act ? 'confused' : 'curious';
  desk.say(m.said, mood, m.done ? 'cheer' : '');
}

function layPlan(desk) {
  const { a, who } = desk;
  const p = { desk };
  p.box = h('textarea', {
    class: 'plan-box',
    rows: '6',
    'aria-label': words.yours,
    placeholder: words.placeholder,
  });
  p.box.value = desk.acting || a.plan || '';
  p.go = button({ type: 'submit', text: words.act(who), disabled: !!desk.acting });
  p.next = button({ text: words.next, onclick: () => desk.open.write() });
  p.change = button({ kind: 'secondary', size: 'small', text: words.change, onclick: () => editing(p, true) });
  p.stage = h('div', { class: 'stage-slot' });
  p.cards = h('div', { class: 'help-cards' });
  p.script = h('div', { class: 'script-slot' });
  p.form = h(
    'form',
    {
      class: 'plan-form',
      onsubmit: (e) => {
        e.preventDefault();
        actOut(p);
      },
    },
    p.box,
    h('div', { class: 'actions' }, p.go),
  );
  return p;
}

export function showPlan(desk) {
  const { a, friend, place, who } = desk;
  desk.header('plan');
  desk.act++;
  place.side.className = 'code-side plan-side';
  const p = layPlan(desk);
  desk.planned = p;
  place.sideSlot.replaceChildren(talkBox(desk, codeWords.tellStuck, (message, again) => askHelp(desk, message, again)));
  place.work.className = 'code-work plan';
  place.work.replaceChildren(
    h(
      'section',
      { class: 'panel plan-panel', 'aria-label': words.yours },
      h('h2', { class: 'ask-title', text: words.title }),
      problemLine(a),
      p.script,
      p.form,
    ),
    h('section', { class: 'panel stage-panel', 'aria-label': words.whatTheyDid(who) }, p.stage, p.cards),
    place.side,
  );
  drawStage(p);
  const told = [...a.help].reverse().find((x) => x.told);
  if (told) took(p, told);
  if (a.example) p.cards.prepend(exampleCard(a.example));
  drawScript(p);
  editing(p, !a.act);
  desk.showLine(a.act ? a.said || '' : '');
  // the face follows the run on screen: no laugh left over from the step before
  friend.stop();
  if (desk.acting) friend.setMood('thinking');
  else friend.setMood(!a.act ? 'listening' : passes(a.plan_results || []) ? 'gotit' : 'confused');
}
