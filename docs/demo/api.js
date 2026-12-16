// The server API under /api/v1/, and what the page remembers between screens.

const token = document.querySelector('meta[name="page-token"]')?.content || '';
// the server did not answer at all: what happened and what to do, for a line (error) and for a whole screen (down)
const down = { title: 'Ducklet is not answering', hint: 'Start it with “ducklet serve”, then try again.' };
const DOWN = `${down.title}. ${down.hint}`;
const offline = { title: 'The recording did not load', hint: 'Check your connection, then try again.' };
// the recorded demo (docs/demo): answers come from recordings in demo.js, never from a server
const demo = document.documentElement.dataset.demo === '1' ? import('./demo.js') : null;

async function send(path, init) {
  if (demo) {
    try { return await (await demo).answer(path, init); } catch { return { ok: false, status: 0, data: {}, error: `${offline.title}. ${offline.hint}`, down: offline }; }
  }
  try {
    const res = await fetch('api/v1' + path, { cache: 'no-store', ...init });
    let data = {};
    let own = true;  // the server answers in JSON, errors too
    try { data = await res.json(); } catch { own = false; /* an empty or broken body */ }
    // "not found" or "bad gateway" that is not the server's own JSON (a plain file host, a proxy): the server is not there
    if (!own && [404, 502, 503, 504].includes(res.status)) return { ok: false, status: res.status, data: {}, error: DOWN, down };
    return { ok: res.ok, status: res.status, data, error: res.ok ? '' : data.error || 'Something went wrong.' };
  } catch {
    return { ok: false, status: 0, data: {}, error: DOWN, down };
  }
}

export const get = (path) => send(path);

export const post = (path, body = {}) => send(path, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'X-Page-Token': token },
  body: JSON.stringify(body),
});

/** The words of a recording. `session` lets the voice service expect the lesson's terms. */
export const transcribe = (blob, session = '') => send(`/transcribe?session=${encodeURIComponent(session)}`, {
  method: 'POST',
  headers: { 'Content-Type': blob.type || 'audio/webm', 'X-Page-Token': token },
  body: blob,
});

const kept = (key) => { try { return localStorage.getItem(key) || ''; } catch { return ''; } };
const keep = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } };

export const app = {
  friend: null, friends: {}, voice: true, due: 0, lessons: [],
  speaks: 'en',        // what the friend speaks: 'en', 'zh' or 'same' (the learner's own language)
  service: 'none',     // the AI service that is set, or 'none'
  canTalk: false,      // a voice service is set (Gemini or ElevenLabs), so the voice and the microphone can work
  started: new Set(),  // sessions started on this page: their hello line is acted out once
};

/** The friend's voice for a line: a WAV blob, or null when there is no voice. Never shows an error. */
export async function speak(text, friend, mood = '') {
  if (!app.voice || !app.canTalk) return null;
  if (demo) {
    const file = (await demo).voice(text, friend);
    if (!file) return null;
    try { const res = await fetch(file); return res.ok ? await res.blob() : null; } catch { return null; }
  }
  try {
    const res = await fetch('api/v1/speak', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Page-Token': token },
      body: JSON.stringify({ text, friend, mood }),
    });
    if (res.status === 409) app.canTalk = false;
    if (!res.ok || !(res.headers.get('Content-Type') || '').startsWith('audio/')) return null;
    return await res.blob();
  } catch {
    return null;
  }
}

/** A line of the friend to play: with ElevenLabs a URL that plays while the voice is still being made (its first
 *  piece comes in about half a second), else the whole clip as `speak` gives it, else null. */
export async function voice(text, friend, mood = '') {
  if (!app.voice || !app.canTalk) return null;
  if (demo) return (await demo).voice(text, friend);
  try {
    const res = await fetch('api/v1/speak/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Page-Token': token },
      body: JSON.stringify({ text, friend, mood }),
    });
    if (res.ok) {
      const { url } = await res.json();
      if (url) return url;
    }
  } catch { /* the whole clip below */ }
  return speak(text, friend, mood);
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
  if (r.ok) {
    takeSettings(r.data);
    app.lessons = r.data.lessons || [];
    app.due = r.data.due || 0;
    app.path = r.data.path || [];      // the problems to do first, easy to hard
    app.passed = new Set(r.data.passed || []);  // problems whose tests all passed at least once
    app.skills = r.data.skills || [];  // the skill map across problems
    app.practice = r.data.practice || { due: [], next: null, owed: [] };  // practice problems due (twins.py)
    app.service = r.data.service || 'none';
    app.featured = r.data.featured || '';  // the recorded demo's one problem; the app's server never sends it
  }
  return r;
}

export async function loadSettings() {
  const r = await get('/settings');
  if (r.ok) takeSettings(r.data);
  return r;
}

export async function saveSettings(body) {
  const r = await post('/settings', body);
  if (r.ok) takeSettings(r.data);
  return r;
}

export const friendName = (id) => app.friends[id]?.name || 'Your friend';
