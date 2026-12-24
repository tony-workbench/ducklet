// The recorded demo: the same page, answered from recordings instead of a server. Nothing is sent anywhere.
// api.js loads this file only when <html data-demo="1"> (written by scripts/export_demo_site.py).
//
// data.json lists one recording per friend. A recording (scripts/record_demo.py) is one real session in order:
// every answer the server gave ("x" items) and every step the learner took ("act" items: text typed into a box, a
// button pressed). The demo marks the next step on the page and fills in what the learner typed, so the visitor
// only presses the marked button. Each friend's lines play in the voice that was recorded for them.

import { keep, recall } from './kept.js';
import { nowShown, startReading, stillReading } from './demo-read.js';
import { pause, twice } from './dom.js';
import { common } from './strings.js';
import { demo as words } from './strings-more.js';

const FRIEND_KEY = 'ducklet.demo-friend';
const PLACE_KEY = 'ducklet.demo-place'; // kept only over a reload that the page needs for itself (retry.js)
export const PAUSE_MS = 900; // the friend "thinks" for a moment before a recorded answer
const LOOK_MS = 250; // the page is looked over again this long after it last changed
const LONGEST_MS = 1000;
const visit = () => sessionStorage;

const state = {
  index: null, // data.json: {problem, title, friend, recordings: {friend: file}, hello}
  rec: null, // the recording being played: {friend, items, audio}
  at: 0, // items before this one have happened
  picked: '', // the friend the visitor chose, or '' until they choose: the page then opens on the picker
  touched: false, // browsers only allow sound after the visitor has pressed something
  waiting: 0, // answers on their way: no ring until they are in
  pressed: -1, // the marked button the visitor pressed, while the request it makes is on its way
  line: '', // what the friend says on the page now
  held: null, // the next program {el, value}, not in the editor yet: the result and the line about it are being read
  report: null, // results.json
  timer: 0,
  changed: 0, // when the page first changed since the last look
};
/** The page's elements the demo holds on to. */
const els = {
  note: null, // the line at the foot
  marked: null, // the ringed button
  shown: null, // the button last brought into view
};
const loaded = new Map(); // friend -> their recording

export const info = {
  get friends() {
    return Object.keys(state.index?.recordings || {});
  },
  get problem() {
    return state.index?.problem || '';
  },
  /** Lines the page asked to say that have no recording (tests/ui/check_demo.py fails on any). */
  unvoiced: [],
  /** Where the recording stands, for a check that finds no way on. */
  get place() {
    const { at, waiting, pressed, line, held, rec } = state;
    const { x, method, path, act, sel, text } = rec?.items[at] || {};
    return { at, waiting, pressed, line, held: !!held, next: { x, method, path, act, sel, text } };
  },
};

const ok = (body) => ({ ok: true, status: 200, data: structuredClone(body), code: '', error: '' });
const no = (status, error) => ({ ok: false, status, data: { error }, code: '', error });
const routeOf = (path) => path.split('?')[0];
const isPost = (item) => item.x && item.method === 'POST';
/** Requests the page sends by itself; every other one comes from a press. */
const BY_ITSELF = /\/(match|reply)$/;
const answerOf = (item, data = item.data) =>
  item.status < 300 ? ok(data) : no(item.status, item.data?.error || common.somethingWrong);

/** A file of the demo. One that does not come is asked for once more. */
const fetchFile = (path) => twice(async () => (await fetch(path)).json());

async function load(friend, chosen) {
  if (!loaded.has(friend)) loaded.set(friend, await fetchFile(state.index.recordings[friend]));
  state.rec = structuredClone(loaded.get(friend)); // a copy: replaying may move a step, never the original
  state.at = 0;
  if (chosen) {
    state.picked = friend;
    keep(FRIEND_KEY, friend, visit);
  }
  mark();
}

let starting = null;
/** Loads the index and a recording once, however many requests ask for it at the same time. */
export function ready() {
  starting ??= start().catch((err) => {
    starting = null;
    throw err;
  });
  return starting;
}

async function start() {
  state.index = await fetchFile('data.json');
  const before = recall(FRIEND_KEY, visit);
  const again = state.index.recordings[before] ? before : '';
  await load(again || state.index.friend, !!again);
  if (again) state.at = Number(recall(PLACE_KEY, visit)) || 0;
  keep(PLACE_KEY, '', visit);
  window.addEventListener('reload-once', () => keep(PLACE_KEY, String(state.at), visit));
  const touch = () => {
    state.touched = true;
  };
  for (const type of ['pointerdown', 'keydown']) {
    document.addEventListener(type, touch, { capture: true, once: true });
  }
  document.addEventListener('click', followed, { capture: true });
  window.addEventListener('hashchange', banner);
  banner();
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
}

/** One short line at the foot of the page, under the app and outside it: what is recorded, and what to press
 *  while a button is ringed. The pick screen asks its own question, so there it only names the problem. */
function banner() {
  if (!els.note) {
    els.note = document.createElement('footer');
    els.note.className = 'demo-banner';
    document.body.append(els.note);
  }
  const { index, rec, at, picked } = state;
  const screen = location.hash.replace(/^#/, '').split('/')[0] || 'home';
  // the ring is on the problem's own screens, and only while the recording has steps left
  const press = ['home', 'code', 'session'].includes(screen) && rec.items.slice(at).some((item) => !item.x);
  const who = rec.items.find((item) => item.x && item.data?.friends)?.data.friends[picked]?.name || picked;
  const text =
    !picked || screen === 'pick'
      ? words.run(index.title)
      : words.runWith(index.title, who) + (press ? words.press : '');
  if (els.note.textContent !== text) els.note.textContent = text;
  els.note.hidden = !picked && !location.hash; // the first look says it without a note
}

// --- the answers -----------------------------------------------------------------------------------------

/** The settings as recorded, with the friend the visitor picked (none yet: the page shows the picker). */
const settings = (data) => ({ ...data, friend: state.picked || null });

/** The answer to a GET: the first one recorded after the last step taken, else the latest one before it. */
function recordedGet(path) {
  const { items } = state.rec;
  const same = (item) => item.x && item.method === 'GET' && routeOf(item.path) === routeOf(path);
  const next = items.findIndex((item, i) => i >= state.at && isPost(item));
  const ahead = items.slice(state.at, next < 0 ? undefined : next).find(same);
  // a screen opened out of order (Results, Cards) before the session reached it: its first recorded answer
  return ahead || items.slice(0, state.at).reverse().find(same) || items.find(same) || null;
}

/** The Cards screen: none until the recorded session has ended, then the cards it made, due in a day as the
 *  summary says (the recording's own clock times are long past). */
function cards() {
  const { items } = state.rec;
  const end = items.findIndex((item) => isPost(item) && item.path.startsWith('/sessions/') && item.data?.done);
  if (end < 0 || end >= state.at) return [];
  const tomorrow = Date.now() / 1000 + 86400;
  return (items[end].data?.cards || []).map((card) => ({ ...card, due: tomorrow }));
}

/** The Results screen: the published help test (results.json, copied by scripts/export_demo_site.py from
 *  results/claude/leak-report.json) and, as on a fresh install, nothing solved again later yet. */
async function results() {
  try {
    state.report ??= await fetchFile('results.json');
  } catch {
    state.report = { state: 'unreadable', rows: [] };
  }
  return ok({ ...state.report, learning: { later: [0, 0], right_after: [0, 0], rows: [] } });
}

function answerGet(path) {
  const route = routeOf(path);
  const item = recordedGet(path);
  if (!item && route === '/cards') return ok({ cards: cards() });
  if (!item && route === '/results') return results();
  if (!item) return no(404, words.notRecorded);
  if (route === '/settings') return answerOf(item, settings(item.data));
  if (route === '/lessons') return answerOf(item, { ...settings(item.data), featured: state.index.problem });
  return answerOf(item);
}

async function pickFriend(friend) {
  if (!state.index.recordings[friend]) return no(409, words.readOnly);
  await load(friend, true);
  return ok(settings(recordedGet('/settings')?.data || {}));
}

/** Moves the recording to the answer `i`. A request that a press makes shows that every step before it has happened,
 *  also when the press came before its button was marked. One that the page sends by itself (a reply, while "I'm done"
 *  was pressed in the recording) shows only what was seen: a step not taken yet moves to just after this answer. */
function moveTo(i) {
  const { rec, at, pressed } = state;
  if (!BY_ITSELF.test(routeOf(rec.items[i].path))) {
    state.at = i + 1;
    state.pressed = -1;
    return;
  }
  const cut = pressed >= at && pressed < i ? pressed + 1 : at;
  const between = rec.items.slice(cut, i);
  const head = rec.items.slice(0, cut).concat(between.filter((x) => x.x));
  rec.items = [...head, rec.items[i], ...between.filter((x) => !x.x), ...rec.items.slice(i + 1)];
  state.at = head.length + 1;
  state.pressed = -1;
}

export async function answer(path, init) {
  await ready();
  if (init?.method !== 'POST') return answerGet(path);
  const route = routeOf(path);
  if (route === '/transcribe') return no(409, words.noTalk);
  const body = typeof init.body === 'string' ? JSON.parse(init.body || '{}') : {};
  if (route === '/settings' && Object.keys(body).join() === 'friend') return pickFriend(body.friend);
  // a card marked on the Cards screen: nothing is kept, the screen just moves on
  if (route === '/cards/grade') return ok({ card: cards().find((card) => card.id === body.id) || null });
  if (route === '/code' && body.lesson && body.lesson !== state.index.problem) return no(409, words.otherProblem);
  // the friend looks by itself after a long stillness: the recorded help belongs to the visitor's own questions
  if (body.idle) return ok({ text: '' });
  const i = state.rec.items.findIndex((item, n) => n >= state.at && isPost(item));
  const item = state.rec.items[i];
  if (!item || routeOf(item.path) !== route) return no(409, words.readOnly);
  moveTo(i);
  ring(null); // a second press on the same button is not the next step
  state.waiting += 1;
  await pause(PAUSE_MS);
  state.waiting -= 1;
  startReading(mark); // the friend's next line is on its way: the program waits for it
  schedule(); // not now: the page has not got the answer yet
  return answerOf(item);
}

/** The recorded voice of `friend` saying `text`: a URL, or null (nothing pressed yet, or no recording of it). */
export function voice(text, friend) {
  const { index, rec, touched } = state;
  const who = friend || rec?.friend;
  const hello = index?.hello?.[who]; // each friend's hello on the pick screen
  const file = rec?.audio?.[who]?.[text] || (hello?.text === text ? hello.file : null);
  if (!file && text && touched) info.unvoiced.push(`${who}: ${text}`);
  return file && touched ? file : null;
}

// --- the guide: the next step of the recording, marked on the page -------------------------------------------

function lookIn(ms) {
  clearTimeout(state.timer);
  state.timer = setTimeout(mark, ms);
}

/** Looks once the page has come to rest, or after a second on a page that never does. */
function schedule() {
  const now = performance.now();
  state.changed ||= now;
  lookIn(Math.max(0, Math.min(LOOK_MS, state.changed + LONGEST_MS - now)));
}

/** The screen the next step was taken on. The one before it can still be there, with a box and a button like it. */
function rightScreen() {
  const last = state.rec.items.slice(0, state.at).reverse().find(isPost);
  const route = last ? routeOf(last.path) : '';
  let screen = last ? 'code' : 'home';
  if (route.startsWith('/sessions/') || route.endsWith('/explain')) screen = 'session';
  return document.querySelector('.screen')?.dataset.screen === screen;
}

/** The element a recorded step was taken on, if it is on the page now. */
function target(act) {
  const all = [...document.querySelectorAll(act.sel)].filter(
    (el) => el.offsetParent !== null || el === document.activeElement,
  );
  if (act.text === undefined) return all[0] || null;
  const said = (el) => (el.textContent || '').replace(/\s+/g, ' ').trim();
  return all.find((el) => said(el) === act.text) || all.find((el) => said(el).includes(act.text)) || null;
}

/** Puts `value` in a box the way typing would, so the page sees an ordinary input event. */
function fill(el, value) {
  if (el.value === value) return;
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

/** Changing the program clears its test results and the friend's line, so the next one waits until the line has been
 *  read and heard, or until the visitor presses on. In how many milliseconds to look again. */
const mustWait = (el) =>
  el.matches('.editor') && document.querySelector('.status-line.fail') ? stillReading(state.line) : 0;

/** All of it is on the screen, with nothing over it. */
function onShow(el) {
  const { left, right, top, bottom } = el.getBoundingClientRect();
  const x = (left + right) / 2;
  return [top + 2, bottom - 2].every((y) => el.contains(document.elementFromPoint(x, y)));
}

/** It stands in a box that stays in the window, like the one to answer in: scrolling would only move what is under it. */
function stays(el) {
  for (let box = el; box; box = box.parentElement) {
    if (/sticky|fixed/.test(getComputedStyle(box).position)) return true;
  }
  return false;
}

/** Scrolls to `el`, unless that takes away what the friend says: the words come first where not both have room. */
function bringIn(el) {
  const line = document.querySelector('.speech-text');
  const { scrollX, scrollY } = window;
  const read = line && onShow(line);
  el.scrollIntoView({ block: 'nearest' });
  if (read && !onShow(line)) window.scrollTo(scrollX, scrollY);
}

function ring(el) {
  els.marked?.classList.remove('demo-next');
  els.marked = el;
  if (!el) return;
  el.classList.add('demo-next');
  // a new button to press is brought into view once, clear of the line at the foot (scroll-margin in demo.css)
  if (el !== els.shown && !onShow(el) && !stays(el)) bringIn(el);
  els.shown = el;
}

/** Fills the boxes of the next learner step and marks the button that comes after them. Stops at a step the page
 *  has not reached yet, and at a request: the visitor's press makes it. */
function mark() {
  clearTimeout(state.timer);
  state.changed = 0;
  if (!state.rec) return;
  if (els.note) banner();
  ring(null);
  state.held = null;
  state.line = document.querySelector('.speech-text')?.textContent || '';
  nowShown(`${document.querySelector('.status-line')?.textContent}|${state.line}`, mark);
  if (state.waiting || !rightScreen()) return;
  for (const item of state.rec.items.slice(state.at)) {
    if (isPost(item)) return;
    if (item.x) continue;
    const el = target(item);
    if (!el) return;
    if (item.act !== 'fill') {
      ring(el);
      return;
    }
    const left = el.value === item.value ? 0 : mustWait(el);
    if (!left) fill(el, item.value);
    else {
      state.held = { el, value: item.value };
      lookIn(left);
    }
  }
}

/** A press on the marked button moves the guide past it when nothing is asked of the server for it (Next step,
 *  Change the plan); a press that asks the server moves it when the request comes (answer). */
function followed(event) {
  if (!els.marked?.contains(event.target)) return;
  if (state.held) fill(state.held.el, state.held.value);
  state.held = null;
  const { items } = state.rec;
  const i = items.findIndex((item, n) => n >= state.at && (isPost(item) || item.act === 'click'));
  if (i >= 0 && !items[i].x && target(items[i]) === els.marked) {
    const after = items.slice(i + 1).find((next) => !(next.x && next.method === 'GET'));
    if (after && isPost(after)) state.pressed = i;
    else state.at = i + 1;
  }
  ring(null); // pressed: a second press in the same moment is not the next step
  schedule();
}
