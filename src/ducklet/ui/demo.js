// The recorded demo: the same page, answered from recordings instead of a server. Nothing is sent anywhere.
// api.js loads this file only when <html data-demo="1"> (written by scripts/export_demo_site.py).
//
// data.json lists one recording per friend. A recording (scripts/record_demo.py) is one real session in order:
// every answer the server gave ("x" items) and every step the learner took ("act" items: text typed into a box,
// a button pressed). The demo marks the next step on the page and fills in what the learner typed, so the
// visitor only presses the marked button. Each friend's lines play in the voice that was recorded for them.

const FRIEND_KEY = 'ducklet.demo-friend';
const PAUSE = 900;  // the friend "thinks" for a moment before a recorded answer
const READ_ONLY = 'This is a recording. Pick a friend and press the ringed button; everything else works in the real app.';
const OTHER_PROBLEM = 'This recording has one problem. The others work in the real app.';

let index = null;  // {problem, friend, recordings: {friend: file}}
let rec = null;    // the recording being played: {friend, items, audio}
let picked = '';    // the friend the visitor chose, or '' until they choose: the page then opens on the picker
let at = 0;        // items before this one have happened
let touched = false;  // browsers only allow sound after the visitor has pressed something
const loaded = new Map();

const ok = (body) => ({ ok: true, status: 200, data: structuredClone(body), error: '' });
const no = (status, error) => ({ ok: false, status, data: { error }, error });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const routeOf = (path) => path.split('?')[0];

function remember(value) {
  try { sessionStorage.setItem(FRIEND_KEY, value); } catch { /* private mode */ }
}
function recall() {
  try { return sessionStorage.getItem(FRIEND_KEY) || ''; } catch { return ''; }
}

async function load(friend, chosen) {
  if (!loaded.has(friend)) loaded.set(friend, await (await fetch(index.recordings[friend])).json());
  rec = structuredClone(loaded.get(friend));  // a copy: replaying may move a step (answer), never the original
  at = 0;
  if (chosen) { picked = friend; remember(friend); }
  mark();
  if (note) banner();
}

let starting = null;
/** Loads the index and a recording once, however many requests ask for it at the same time. */
export function ready() {
  starting ??= start().catch((err) => { starting = null; throw err; });
  return starting;
}

async function start() {
  index = await (await fetch('data.json')).json();
  const again = index.recordings[recall()] ? recall() : '';
  await load(again || index.friend, !!again);
  for (const type of ['pointerdown', 'keydown']) {
    document.addEventListener(type, () => { touched = true; }, { capture: true, once: true });
  }
  document.addEventListener('click', followed, { capture: true });
  window.addEventListener('hashchange', banner);
  banner();
  new MutationObserver(() => schedule()).observe(document.body, { childList: true, subtree: true });
}

export const info = {
  get friends() { return Object.keys(index?.recordings || {}); },
  get problem() { return index?.problem || ''; },
  /** Lines the page asked to say that have no recording (tests/ui/check_demo.py fails on any). */
  unvoiced: [],
};

let note = null;
const NAMES = { leo: 'Leo', rin: 'Rin', kai: 'Kai', roxy: 'Roxy', mia: 'Mia' };
const nameOf = (id) => NAMES[id] || id;

/** One short line at the foot of the page: what is recorded, and what to press while a button is ringed. The
 *  pick screen asks its own question, so there the line only names the problem. */
function banner() {
  if (!note) {
    note = document.createElement('p');
    note.className = 'demo-banner';
    document.body.append(note);
  }
  const screen = location.hash.replace(/^#/, '').split('/')[0] || 'home';
  // the ring is on the problem's own screens, and only while the recording has steps left
  const press = ['home', 'code', 'session'].includes(screen) && rec.items.slice(at).some((item) => !item.x);
  const text = !picked || screen === 'pick' ? `Recorded run: ${index.title}`
    : `Recorded run: ${index.title} with ${nameOf(picked)}${press ? '. Press the ringed button.' : ''}`;
  if (note.textContent !== text) note.textContent = text;
}

/** The settings as recorded, with the friend the visitor picked (none yet: the page shows the picker). */
function settings(data) {
  return { ...data, friend: picked || null };
}

/** The answer to a GET: the first one recorded after the last step taken, else the latest one before it. */
function recordedGet(path) {
  const same = (item) => item.x && item.method === 'GET' && (item.path === path || routeOf(item.path) === routeOf(path));
  for (let i = at; i < rec.items.length; i += 1) {
    const item = rec.items[i];
    if (item.x && item.method === 'POST') break;
    if (same(item)) return item;
  }
  for (let i = Math.min(at, rec.items.length) - 1; i >= 0; i -= 1) if (same(rec.items[i])) return rec.items[i];
  // a screen opened out of order (Results, Cards) before the session reached it: its first recorded answer
  return rec.items.find(same) || null;
}

/** The Cards screen: none until the recorded session has ended, then the cards it made, due in a day as the
 *  summary says (the recording's own clock times are long past). */
function cards() {
  const end = rec.items.findIndex((item) => item.x && item.method === 'POST' && item.path.endsWith('/finish'));
  if (end < 0 || end >= at) return [];
  const tomorrow = Date.now() / 1000 + 86400;
  return (rec.items[end].data?.cards || []).map((card) => ({ ...card, due: tomorrow }));
}

/** The Results screen: the published leak test (results.json, copied by scripts/export_demo_site.py from
 *  results/leak-report.json) and, as on a fresh install, nothing solved again later yet. */
let report = null;
async function results() {
  try { report ??= await (await fetch('results.json')).json(); } catch { report = { rows: [] }; }
  return ok({ ...report, learning: { later: [0, 0], right_after: [0, 0], rows: [] } });
}

/** The next POST of the recording, with only learner steps (or GETs) before it. */
function nextPost() {
  for (let i = at; i < rec.items.length; i += 1) {
    const item = rec.items[i];
    if (item.x && item.method === 'POST') return i;
  }
  return -1;
}

export async function answer(path, init) {
  await ready();
  const post = init?.method === 'POST';
  const body = post && typeof init.body === 'string' ? JSON.parse(init.body || '{}') : {};
  const route = routeOf(path);

  if (route === '/transcribe') return no(409, 'Talking works in the real app. Here the words are typed in for you.');
  if (!post) {
    const item = recordedGet(path);
    if (!item && route === '/cards') return ok({ cards: cards() });
    if (!item && route === '/results') return results();
    if (!item) return no(404, 'Not in the recording.');
    const data = route === '/settings' ? settings(item.data)
      : route === '/lessons' ? { ...settings(item.data), featured: index.problem } : item.data;
    return item.status < 300 ? ok(data) : no(item.status, item.data?.error || 'Something went wrong.');
  }
  if (route === '/settings' && Object.keys(body).length === 1 && typeof body.friend === 'string') {
    if (!index.recordings[body.friend]) return no(409, READ_ONLY);
    await load(body.friend, true);
    const item = recordedGet('/settings');
    return ok(settings(item ? item.data : { friend: picked }));
  }
  // a card marked on the Cards screen: nothing is kept, the screen just moves on
  if (route === '/cards/grade') return ok({ card: cards().find((card) => card.id === body.id) || null });
  const i = nextPost();
  const item = i >= 0 ? rec.items[i] : null;
  if (route === '/code' && body.lesson && body.lesson !== index.problem) return no(409, OTHER_PROBLEM);
  if (!item || routeOf(item.path) !== route) return no(409, READ_ONLY);
  // The learner's steps up to the button pressed have happened. A step after it that was written down before
  // this request (the page sent it by itself, say a reply, while "I'm done" was pressed in the recording) is
  // still to come: it moves to just after this answer.
  const cut = pressed >= at && pressed < i ? pressed + 1 : at;
  const between = rec.items.slice(cut, i);
  const head = rec.items.slice(0, cut).concat(between.filter((x) => x.x));
  rec.items = [...head, item, ...between.filter((x) => !x.x), ...rec.items.slice(i + 1)];
  at = head.length + 1;
  pressed = -1;
  waiting += 1;
  await sleep(PAUSE);
  waiting -= 1;
  mark();
  return item.status < 300 ? ok(item.data) : no(item.status, item.data?.error || 'Something went wrong.');
}

/** The recorded voice of `friend` saying `text`: a URL, or null (nothing pressed yet, or no recording of it). */
export function voice(text, friend) {
  const who = friend || rec?.friend;
  const hello = index?.hello?.[who];  // each friend's hello on the pick screen
  const file = rec?.audio?.[who]?.[text] || (hello && hello.text === text ? hello.file : null);
  if (!file && text && touched) info.unvoiced.push(`${who}: ${text}`);
  return file && touched ? file : null;
}

// ---- the guide: the next step of the recording, marked on the page ----

let timer = 0;
let marked = null;
let shown = null;  // the button last brought into view
let waiting = 0;  // answers on their way: no ring until they are in
let pressed = -1;  // the marked button the visitor pressed, while the request it makes is on its way

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(mark, 250);
}

/** The element a recorded step was taken on, if it is on the page now. */
function target(act) {
  const all = [...document.querySelectorAll(act.sel)].filter((el) => el.offsetParent !== null || el === document.activeElement);
  if (act.text === undefined) return all[0] || null;
  const words = (el) => (el.textContent || '').replace(/\s+/g, ' ').trim();
  // the problem's row, when the page's big "Next" panel opens the same problem: ring the big Start button instead
  const big = act.sel === '.lesson-go' && document.querySelector('.next-up:not(.practice)');
  if (big && words(big.querySelector('h1') || big) === act.text && big.querySelector('.next-go')) return big.querySelector('.next-go');
  return all.find((el) => words(el) === act.text) || all.find((el) => words(el).includes(act.text)) || null;
}

/** Puts `value` in a box the way typing would, so the page sees an ordinary input event. */
function fill(el, value) {
  if (el.value === value) return;
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

function unmark() {
  if (marked) marked.classList.remove('demo-next');
  marked = null;
}

/** Fills the boxes of the next learner step and marks the button that comes after them. */
function mark() {
  if (!rec) return;
  if (note) banner();
  unmark();
  if (waiting) return;
  for (let i = at; i < rec.items.length; i += 1) {
    const item = rec.items[i];
    if (item.x) {
      if (item.method === 'POST') return;  // the visitor's press makes this request
      continue;
    }
    const el = target(item);
    if (!el) return;  // the page has not reached this step yet
    if (item.act === 'fill') { fill(el, item.value); continue; }
    marked = el;
    el.classList.add('demo-next');
    // a new button to press is brought into view once, clear of the line at the foot (scroll-margin in app.css)
    if (el !== shown) el.scrollIntoView({ block: 'nearest' });
    shown = el;
    return;
  }
}

/** A press on the marked button moves the guide past it when nothing is asked of the server for it (Next step,
 *  Change the plan); a press that asks the server moves it when the request comes (answer). */
function followed(event) {
  if (!marked || !marked.contains(event.target)) return;
  for (let i = at; i < rec.items.length; i += 1) {
    const item = rec.items[i];
    if (item.x && item.method === 'POST') break;
    if (!item.x && item.act === 'click') {
      const after = rec.items.slice(i + 1).find((next) => !(next.x && next.method === 'GET'));
      if (!(after?.x && after.method === 'POST')) at = i + 1;
      else pressed = i;
      break;
    }
  }
  schedule();
}
