// The server API under /api/v1/, and what the page remembers between screens. Every request goes through `ask`.

import { pause } from './dom.js';
import { missing } from './shapes.js';
import { common } from './strings.js';

const FIRST_LOOK_MS = 150; // a job is asked after this soon, then
const LOOK_EVERY_MS = 300; //   this often,
const LONGEST_JOB_MS = 180000; //   and given up after this long
const ERRORS_KEPT = 10; // page errors told to the server for one load of the page

// the recorded demo (docs/demo): answers come from recordings in demo.js, never from a server
export const isDemo = document.documentElement.dataset.demo === '1';
const demo = isDemo ? import('./demo.js') : null;

const failed = (status, error, more = {}) => ({ ok: false, status, data: {}, code: '', error, ...more });
const wordsOf = (what) => `${what.title}. ${what.hint}`;
const away = () => failed(0, wordsOf(common.down), { down: common.down });

/** One request to the server. Null when it did not answer at all. */
async function ask(path, init = {}) {
  const own = init.method === 'POST' ? { 'X-Ducklet': '1' } : {};
  try {
    return await fetch(`api/v1${path}`, { cache: 'no-store', ...init, headers: { ...own, ...init.headers } });
  } catch {
    return null;
  }
}

/** An answer as the screens get it: { ok, status, data, code, error } and `down` when a whole screen should say
 *  what to do. */
async function read(method, path, res) {
  if (!res) return away();
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* an empty or broken body */
  }
  // "not found" or "bad gateway" that is not the server's own JSON (a plain file host, a proxy): it is not there
  if (data === null && [404, 502, 503, 504].includes(res.status)) return { ...away(), status: res.status };
  if (res.status === 401) return failed(401, wordsOf(common.locked), { code: 'locked', down: common.locked });
  if (!res.ok) return failed(res.status, data?.error || common.somethingWrong, { code: data?.code || '', data });
  if (data === null || missing(method, path, data)) return failed(502, common.badAnswer, { code: 'bad_answer' });
  return { ok: true, status: res.status, data, code: '', error: '' };
}

/** Slow work runs as a job on the server: looks after it until it is done. */
async function followJob(id) {
  const until = Date.now() + LONGEST_JOB_MS;
  let wait = FIRST_LOOK_MS;
  while (Date.now() < until) {
    await pause(wait);
    wait = LOOK_EVERY_MS;
    const res = await ask(`/jobs/${encodeURIComponent(id)}`);
    if (!res || res.status !== 202) return res;
  }
  return undefined;
}

/** One request with its job followed to the end. Null when nothing answered, undefined when it took too long. */
async function askThrough(path, init) {
  const res = await ask(path, init);
  if (res?.status !== 202) return res;
  const { job } = await res.json().catch(() => ({}));
  return job ? followJob(job) : null;
}

async function send(path, init = {}) {
  const method = init.method || 'GET';
  if (demo) {
    try {
      return await (await demo).answer(path, init);
    } catch {
      return failed(0, wordsOf(common.offline), { down: common.offline });
    }
  }
  const res = await askThrough(path, init);
  if (res === undefined) return failed(504, common.slow, { code: 'timeout' });
  return read(method, path, res);
}

const JSON_TYPE = { 'Content-Type': 'application/json' };
const AS_JOB = { Prefer: 'respond-async' }; // a server that knows it answers 202 at once; another one answers directly

export const get = (path) => send(path);

export const post = (path, body = {}) =>
  send(path, {
    method: 'POST',
    headers: { ...JSON_TYPE, ...AS_JOB },
    body: JSON.stringify(body),
  });

/** The words of a recording. `session` lets the voice service expect the lesson's terms. */
export const transcribe = (blob, session = '') =>
  send(`/transcribe?session=${encodeURIComponent(session)}`, {
    method: 'POST',
    headers: { 'Content-Type': blob.type || 'audio/webm', ...AS_JOB },
    body: blob,
  });

export const app = {
  friend: null,
  friends: {},
  voice: true,
  due: 0,
  lessons: [],
  path: [], // the problems to do first, easy to hard
  passed: new Set(), // problems whose tests all passed at least once
  skills: [], // the skill map across problems
  practice: { due: [], next: null, owed: [] }, // practice problems due (twins.py)
  featured: '', // the recorded demo's one problem; the app's server never sends it
  speaks: 'en', // what the friend speaks: 'en', 'zh' or 'same' (the learner's own language)
  service: 'none', // the AI service that is set, or 'none'
  canTalk: false, // a voice service is set (Gemini or ElevenLabs), so the voice and the microphone can work
  unread: 0, // problems whose saved work could not be read
  trace: false, // the server keeps its local trace, so it wants to know when a line was on screen
  started: new Set(), // sessions started on this page: their hello line is acted out once
};

const speech = (text, friend, mood) =>
  askThrough('/speak', {
    method: 'POST',
    headers: { ...JSON_TYPE, ...AS_JOB },
    body: JSON.stringify({ text, friend, mood }),
  });

/** The friend's voice for a line: a WAV blob, or null when there is no voice. Never shows an error. */
export async function speak(text, friend, mood = '') {
  if (!app.voice || !app.canTalk) return null;
  try {
    const file = demo ? (await demo).voice(text, friend) : null;
    if (demo && !file) return null;
    const res = file ? await fetch(file) : await speech(text, friend, mood);
    if (res?.status === 409) app.canTalk = false;
    if (!res?.ok) return null;
    return file || (res.headers.get('Content-Type') || '').startsWith('audio/') ? await res.blob() : null;
  } catch {
    return null;
  }
}

/** A line of the friend to play: with ElevenLabs a URL that plays while the voice is still being made, else the
 *  whole clip as `speak` gives it, else null. */
export async function voice(text, friend, mood = '') {
  if (!app.voice || !app.canTalk) return null;
  if (demo) return (await demo).voice(text, friend);
  // asked directly: the server only hands out an address here and makes the voice behind it
  const body = JSON.stringify({ text, friend, mood });
  const r = await send('/speak/stream', { method: 'POST', headers: JSON_TYPE, body });
  return r.data.url || speak(text, friend, mood);
}

function takeSettings(data) {
  if (data.friends) app.friends = data.friends;
  if ('friend' in data) app.friend = data.friend;
  if ('voice' in data) app.voice = data.voice;
  if ('speak' in data) app.speaks = data.speak;
  if ('can_talk' in data) app.canTalk = !!data.can_talk;
}

export async function loadLessons() {
  const r = await get('/lessons');
  if (!r.ok) return r;
  const d = r.data;
  takeSettings(d);
  Object.assign(app, {
    lessons: d.lessons,
    due: d.due || 0,
    path: d.path || [],
    passed: new Set(d.passed || []),
    skills: d.skills || [],
    practice: d.practice || { due: [], next: null, owed: [] },
    service: d.service || 'none',
    featured: d.featured || '',
    trace: !!d.trace,
    unread: d.attempts_damaged || 0,
  });
  return r;
}

export async function loadSettings() {
  const r = await get('/settings');
  if (r.ok) takeSettings(r.data);
  return r;
}

let saving = Promise.resolve();
/** Saves settings one after another, in the order they were pressed: two quick changes never cross, and the
 *  answer to the older one never puts back what the newer one changed. */
export function saveSettings(body) {
  const mine = saving.then(async () => {
    const r = await post('/settings', body);
    if (r.ok) takeSettings(r.data);
    return r;
  });
  saving = mine;
  return mine;
}

/** The voice's settings in an answer. shortcut: the demo's recordings hold them under their first name. */
export const voiceSettings = (data) => data.voice_settings ?? data.partners ?? {};

export const friendName = (id) => app.friends[id]?.name || common.yourFriend;

/** Exchanges the key in the address that `ducklet serve` printed for this browser's cookie. */
export async function unlock(key) {
  const res = await ask('/unlock', { method: 'POST', headers: JSON_TYPE, body: JSON.stringify({ key }) });
  return !!res?.ok;
}

let told = 0;
const REPORT_AFTER_MS = 1000; // a file that stops loading because the page is left is no fault: by then the page is gone
/** Tells the server that the page broke: the kind of error and where, never its words. */
export function reportError(error, at = '') {
  if (demo || told >= ERRORS_KEPT) return;
  told += 1;
  const place = /([\w.-]+\.js):(\d+)/.exec(at || error?.stack || '');
  const body = { kind: error?.name || 'Error', at: place ? `${place[1]}:${place[2]}` : '' };
  setTimeout(
    () => ask('/page-error', { method: 'POST', headers: JSON_TYPE, body: JSON.stringify(body) }),
    REPORT_AFTER_MS,
  );
}
