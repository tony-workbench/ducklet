// A code lesson on one screen at #code/<id>, in the order a program is really made. Explain is the ordinary session.
//   Understand (code-understand.js): work the first test by hand: what should it give, and how did you get it?
//   Plan (code-plan.js): say the plan in plain words. The friend acts it out word for word and runs it on the tests.
//   Write (code-write.js): turn the plan into Python. The friend steps in by itself when you are stuck.
//   Trace (code-trace.js): your own code runs step by step; the friend stops to ask what comes next.
//
// `desk` is what the steps share: the attempt as the server knows it (`a`), the friend, the places on the page,
// and the few things every step does (say a line, set the one big line on top, open another step).

import { app, friendName, get, post, voice } from './api.js';
import { h, onResize, setText, trouble } from './dom.js';
import { createFriend } from './friend.js';
import { errorLine, working } from './parts.js';
import { showPlan } from './code-plan.js';
import { showTrace } from './code-trace.js';
import { showUnderstand } from './code-understand.js';
import { showWrite } from './code-write.js';
import { keepInSight } from './sight.js';
import { showCurrent, stepsStrip } from './steps.js';
import { common } from './strings.js';

/** The places on the page. The friend's panel is the right column of every step: the friend, their line right
 *  under them, then what you answer. */
function layDesk(friend, who) {
  const place = {
    lineText: h('p', { class: 'speech-text' }),
    head: h('header', { class: 'code-head' }),
    // one big line under the header says the one thing that matters now; the step's next button sits at its end
    statusMain: h('div', { class: 'status-main', 'aria-live': 'polite' }),
    statusAct: h('div', { class: 'status-act' }),
    work: h('div', { class: 'code-work' }),
    sideSlot: h('div', { class: 'side-slot' }),
    error: errorLine(),
  };
  place.speech = h('div', { class: 'speech', 'aria-live': 'polite' }, place.lineText);
  place.status = h('div', { class: 'status-line' }, place.statusMain, place.statusAct);
  place.side = h(
    'aside',
    { class: 'code-side', 'aria-label': who },
    h('div', { class: 'code-friend' }, friend.el),
    place.speech,
    place.sideSlot,
  );
  place.page = h(
    'div',
    { class: 'page code-page', 'data-friend': friend.id },
    place.head,
    place.status,
    place.error.el,
    place.work,
  );
  return place;
}

/** What the friend says on the code screen. A line on show is said aloud once on this page, never twice. */
function speaking(desk) {
  const heard = new Set();
  const { friend, place } = desk;

  /** The line shows at once and stays while the reaction plays; no new line keeps the last one. `mood` 'warm' is
   *  a way of speaking, not a pose. `move` is a clip played first: a cheer when every test passes, say. */
  desk.say = async (text, mood = 'curious', move = '') => {
    if (text) heard.add(text);
    const my = ++desk.act;
    if (text) {
      setText(place.lineText, text);
      desk.sight.show();
    }
    friend.stop(); // a reaction still playing from before ends: the face follows this line
    friend.setMood(mood === 'warm' ? 'gotit' : mood);
    if (move) {
      await friend.play(move);
      if (my !== desk.act) return;
    }
    if (!text) return;
    const blob = await voice(text, desk.a.friend, mood);
    if (blob && my === desk.act && place.speech.isConnected) await friend.say(blob, mood);
  };
  desk.showLine = (text) => {
    setText(place.lineText, text);
    if (text && !heard.has(text)) desk.say(text, 'curious');
  };
}

/** The strip of steps with the ones that can be opened, and the problem's title. */
function drawHeader(desk, step) {
  const { a, open, place } = desk;

  const done = [];
  if (a.understood) done.push('understand');
  if (a.plan_ok) done.push('plan');
  if (a.all_passed) done.push('write');
  if (a.session) done.push('trace');
  const go = { understand: () => open.understand() };
  if (a.understood) go.plan = () => open.plan();
  if (a.plan_ok || a.results) go.write = () => open.write();
  if (a.all_passed) Object.assign(go, { trace: () => open.trace(), explain: () => open.explain() });
  const strip = stepsStrip(step, done, go);
  place.head.replaceChildren(strip, h('h1', { text: a.title }));
  showCurrent(strip);
}

/** Explain is a session about this code: it is started here and opens on its own screen. */
async function startExplain(desk) {
  desk.friend.setMood('thinking');
  const step = desk.place.work.firstChild;
  if (desk.later('explain', () => step.isConnected && startExplain(desk))) return;
  const my = desk.act;
  const res = await desk.ask('explain', { friend: app.friend });
  if (!desk.ctx.alive() || my !== desk.act) return; // the learner went somewhere else meanwhile
  if (!res.ok) {
    desk.friend.setMood('sorry');
    desk.fail(res.error, () => startExplain(desk));
    return;
  }
  app.started.add(res.data.session);
  desk.ctx.go(`session/${res.data.session}`);
}

/** What the learner asks for while the friend is still at something else goes out right after it, in order. The same
 *  thing asked twice goes out once. */
function queueing(desk) {
  const waiting = new Map();
  /** Whether `work` has to wait. It is then done as soon as the friend is free. */
  desk.later = (name, work) => {
    if (desk.busy) waiting.set(name, work);
    return desk.busy;
  };
  /** The same for a button, which says meanwhile that it comes next. */
  desk.inLine = (name, el, work) => {
    if (!desk.busy) return false;
    if (el.hasAttribute('aria-busy')) return true;
    const restore = working(el, common.comesNext);
    waiting.set(name, () => {
      restore();
      if (el.isConnected) work();
    });
    return true;
  };
  desk.goOn = () => {
    while (!desk.busy && waiting.size) {
      const [name, work] = waiting.entries().next().value;
      waiting.delete(name);
      work();
    }
  };
}

/** Tells the style sheet where the columns start, so that the friend's ends with the window (code.css). */
function watchTop({ page, head, status, error, work }) {
  const watcher = onResize(() => {
    page.style.setProperty('--side-top', `${Math.round(work.getBoundingClientRect().top + scrollY)}px`);
  });
  for (const part of [head, status, error.el]) watcher.observe(part);
  return watcher;
}

function makeDesk(attempt, ctx) {
  const who = friendName(attempt.friend);
  const friend = createFriend(attempt.friend);
  const place = layDesk(friend, who);
  const desk = { a: attempt, ctx, who, friend, place, busy: false, acting: '', act: 0 };
  desk.fail = place.error.show;
  queueing(desk);
  /** One request about this problem at a time: `busy` says it is on its way. */
  desk.ask = async (what, body) => {
    desk.busy = true;
    const res = await post(`/code/${desk.a.id}/${what}`, body);
    desk.busy = false;
    setTimeout(desk.goOn, 0);
    return res;
  };
  desk.setStatus = (kind, ...kids) => {
    place.status.className = `status-line ${kind}`;
    place.statusMain.replaceChildren(...kids.filter(Boolean));
  };
  desk.header = (step) => drawHeader(desk, step);
  const steps = {
    understand: showUnderstand,
    plan: showPlan,
    write: showWrite,
    trace: showTrace,
    explain: startExplain,
  };
  /** Opens a step. What went wrong on the one before does not follow. */
  const opener = (show) => (test) => {
    desk.fail('');
    return show(desk, test);
  };
  desk.open = Object.fromEntries(Object.entries(steps).map(([name, show]) => [name, opener(show)]));
  speaking(desk);
  return desk;
}

export async function codeScreen(view, id, ctx) {
  const r = await get(`/code/${id}`);
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  const desk = makeDesk(r.data, ctx);
  view.append(desk.place.page);
  const watcher = watchTop(desk.place);
  desk.sight = keepInSight(desk.place.speech, desk.place.sideSlot);
  const { a, open, friend } = desk;
  if (a.step === 'trace' && a.all_passed && a.trace) await open.trace();
  else if (a.step === 'understand') open.understand();
  else if (a.step === 'plan') open.plan();
  else open.write();
  friend.idle(true);
  friend.warm(['cheer', 'oops', 'gotit']);
  return () => {
    desk.act++;
    watcher.disconnect();
    desk.sight.stop();
    friend.destroy();
  };
}
