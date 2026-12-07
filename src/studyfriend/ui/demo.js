// The recorded demo: the same page, answered from recordings instead of a server. Nothing is sent anywhere.
// api.js loads this file only when <html data-demo="1"> (written by scripts/export_demo_site.py).
//
// data.json lists one recording per friend. A recording (scripts/record_demo.py) is one real session in order:
// every answer the server gave ("x" items) and every step the learner took ("act" items: text typed into a box,
// a button pressed). The demo marks the next step on the page and fills in what the learner typed, so the
// visitor only presses the marked button. Each friend's lines play in the voice that was recorded for them.

const FRIEND_KEY = 'ducklet.demo-friend';
const PAUSE = 900;  // the friend "thinks" for a moment before a recorded answer
const READ_ONLY = 'This is a recording. Pick a friend and press the marked button; everything else works in the real app.';
const OTHER_PROBLEM = 'The demo has one recorded problem. The others work in the real app.';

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

export async function ready() {
  if (index) return;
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

/** One line at the foot of the page: what the demo has (the problem, with every recorded friend) and what to press. */
function banner() {
  if (!note) {
    note = document.createElement('p');
    note.className = 'demo-banner';
    document.body.append(note);
  }
  const all = info.friends.map(nameOf).join(', ').replace(/, ([^,]*)$/, ' and $1');
  note.textContent = !picked || location.hash.startsWith('#pick')
    ? `A recorded demo: the ${index.title} problem with each of the friends: ${all}. Pick one.`
    : `Recorded: ${index.title} with ${nameOf(picked)}. Press the ringed button.`;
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

  if (route === '/transcribe') return no(409, 'Talking works in the real app. In the demo the words are typed in for you.');
  if (!post) {
    const item = recordedGet(path);
    if (!item) return no(404, 'Not in the recording.');
    const data = route === '/settings' || route === '/lessons' ? settings(item.data) : item.data;
    return item.status < 300 ? ok(data) : no(item.status, item.data?.error || 'Something went wrong.');
  }
  if (route === '/settings' && Object.keys(body).length === 1 && typeof body.friend === 'string') {
    if (!index.recordings[body.friend]) return no(409, READ_ONLY);
    await load(body.friend, true);
    const item = recordedGet('/settings');
    return ok(settings(item ? item.data : { friend: picked }));
  }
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
