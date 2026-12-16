// On the summary, the learner's own spoken turns, sentence by sentence, played from their own recording.
// And the "Too much" flag on a line of the friend.
//
// A recording is kept here, in this page's memory, from the moment it is made until the page is closed or
// reloaded, for the session in progress only. It is never written to disk, and this file sends it nowhere:
// the one place a recording goes is the speech service that writes down its words, as before.

import { post } from './api.js';
import { h } from './dom.js';

const MAX_CLIPS = 60;       // holds of the talk button kept for one session
const LEAD_S = 0.12;        // a sentence starts playing this much before its first word
const DEFAULT_BAR_MS = 2000;

let keptFor = '';           // the session the recordings belong to
const kept = new Map();     // turn -> [{ blob, text, words }], one entry per hold of the talk button

/** Keeps the recordings of one spoken turn. Another session's recordings are dropped first. */
export function keepTurn(sessionId, turn, clips) {
  if (keptFor !== sessionId) {
    kept.clear();
    keptFor = sessionId;
  }
  const usable = (clips || []).filter((c) => c && c.blob && c.text);
  const total = [...kept.values()].reduce((n, list) => n + list.length, 0);
  if (usable.length && total + usable.length <= MAX_CLIPS) kept.set(turn, usable);
}

/** The recordings kept for a turn of a session, or an empty list. */
export const clipsOf = (sessionId, turn) => (keptFor === sessionId ? kept.get(turn) || [] : []);

/** A text cut into sentences at . ! ? and the ellipsis. */
export function sentences(text) {
  return (String(text || '').match(/[^.!?…]+[.!?…]*["'”’)]*\s*/g) || []).map((part) => part.trim()).filter(Boolean);
}

/** The sentences of one recording with the times they were said, from the speech service's word times
 *  ([{word, start, end}] in seconds): [{text, start, end, pause_ms}]. `pause_ms` is the longest silence inside
 *  the sentence or right before it. Without usable word times `start` is null for every sentence: the page
 *  then knows only which recording a sentence is in. A pure function. */
export function alignSentences(text, words) {
  const parts = sentences(text);
  const timed = (Array.isArray(words) ? words : [])
    .filter((w) => w && Number.isFinite(w.start) && Number.isFinite(w.end) && w.end >= w.start && w.start >= 0)
    .sort((a, b) => a.start - b.start);
  if (!timed.length) return parts.map((part) => ({ text: part, start: null, end: null, pause_ms: 0 }));
  const counts = parts.map((part) => part.split(/\s+/).length);
  const total = counts.reduce((a, b) => a + b, 0);
  const exact = total === timed.length;  // one word time per written word: the usual case
  const gapBefore = timed.map((w, i) => (i ? Math.max(0, Math.round((w.start - Math.max(...timed.slice(0, i).map((x) => x.end))) * 1000)) : 0));
  let seen = 0;
  return parts.map((part, n) => {
    const from = Math.min(timed.length - 1, exact ? seen : Math.round((seen / total) * timed.length));
    seen += counts[n];
    const to = Math.max(from + 1, Math.min(timed.length, exact ? seen : Math.round((seen / total) * timed.length)));
    return { text: part, start: timed[from].start, end: timed[to - 1].end, pause_ms: Math.max(...gapBefore.slice(from, to)) };
  });
}

// --- playing ---------------------------------------------------------------------------------------------

let context = null;  // made on the first press
let run = 0;         // counts presses, so a stopped playback does nothing more
let stopNow = null;  // stops what is playing and clears its marks
let decodedOf = null;  // the recording decoded last: { blob, buffer }

async function decode(blob) {
  if (decodedOf?.blob === blob) return decodedOf.buffer;
  const buffer = await context.decodeAudioData(await blob.arrayBuffer());
  decodedOf = { blob, buffer };
  return buffer;
}

let before = null;

/** `fn` runs each time a recording is about to play, so the page can stop its other sounds first. */
export function beforePlaying(fn) {
  before = fn;
}

export function stopPlaying() {
  run += 1;
  const stop = stopNow;
  stopNow = null;
  stop?.();
}

/** Plays a turn's recordings from `offset` seconds into recording `k`, then the ones after it. `onTime(k, t)`
 *  is called while it plays and `onTime(-1, 0)` when it stops. */
async function playFrom(clips, k, offset, onTime) {
  stopPlaying();
  before?.();
  const my = run;
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return;
  context = context || new Context();
  context.resume().catch(() => {});
  let timer = 0;
  let source = null;
  stopNow = () => {
    clearInterval(timer);
    try { source?.stop(); } catch { /* not started */ }
    onTime(-1, 0);
  };
  try {
    for (let i = k; i < clips.length && my === run; i += 1) {
      const buffer = await decode(clips[i].blob);
      if (my !== run) return;
      const at = i === k ? Math.max(0, Math.min(offset, buffer.duration - 0.05)) : 0;
      source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      const began = context.currentTime - at;
      const ended = new Promise((resolve) => source.addEventListener('ended', resolve));
      source.start(0, at);
      onTime(i, at);
      timer = setInterval(() => onTime(i, context.currentTime - began), 80);
      await ended;
      clearInterval(timer);
    }
  } catch { /* a recording this browser cannot decode: nothing plays */ }
  if (my === run) stopPlaying();
}

// --- the summary's section ---------------------------------------------------------------------------------

const same = (a, b) => a.replace(/\s+/g, ' ').trim() === b.replace(/\s+/g, ' ').trim();
const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;

/** One spoken turn of the learner's, as the summary's row for the parts it explained shows it: a play button
 *  (when this page still holds the recording), the strip of speech and pauses when the sentences cannot carry
 *  the pauses themselves, and the words as sentences. A sentence is a button that plays the recording from
 *  there; a sentence with a long pause carries its length. `row` is the server's word on the turn
 *  (`mastery.turns`); `clips` are the recordings; `strip` draws a turn's speech and pauses.
 *  Returns { button, strip, words }. */
export function spokenTurn(entry, row, clips, strip) {
  const bar = row?.long_pause_ms || DEFAULT_BAR_MS;
  const whole = clips.length && same(clips.map((c) => c.text).join(' '), entry.text);
  // each sentence with the recording it is in; when the words were edited after speaking, the turn plays as one
  const parts = whole
    ? clips.flatMap((clip, k) => alignSentences(clip.text, clip.words).map((s) => ({ ...s, k })))
    : sentences(entry.text).map((text) => ({ text, start: null, end: null, pause_ms: 0, k: 0 }));
  const located = parts.some((part) => part.start !== null);  // the pauses show on their sentences: no strip needed
  const els = [];
  let nowPlaying = false;
  let button = null;

  const onTime = (k, t) => {
    nowPlaying = k >= 0;
    button?.setAttribute('aria-pressed', String(nowPlaying));
    button?.setAttribute('aria-label', nowPlaying ? 'Stop' : 'Play what you said');
    parts.forEach((part, i) => {
      let on = nowPlaying && (!whole || k === part.k);
      if (on && whole && part.start !== null) {  // with word times: only the sentence being said
        const next = parts[i + 1];
        on = t >= part.start - LEAD_S - 0.05 && !(next && next.k === k && t >= next.start - LEAD_S - 0.05);
      }
      els[i].classList.toggle('playing', on);
    });
  };
  const press = (k, at) => () => (nowPlaying && k === null ? stopPlaying() : playFrom(clips, k ?? 0, at, onTime));
  if (clips.length) {
    button = h('button', { type: 'button', class: 'replay-play', 'aria-pressed': 'false', 'aria-label': 'Play what you said',
      onclick: press(null, 0) });
  }

  const words = h('p', { class: 'replay-words' }, parts.map((part) => {
    const stuck = part.pause_ms >= bar;
    const label = [stuck ? h('i', { class: 'stuck-mark', text: seconds(part.pause_ms), title: 'A long pause' }) : null, part.text];
    const el = clips.length
      ? h('button', { type: 'button', class: stuck ? 'sentence stuck' : 'sentence',
        onclick: press(part.k, part.start === null ? 0 : Math.max(0, part.start - LEAD_S)) }, label)
      : h('span', { class: stuck ? 'sentence stuck' : 'sentence' }, label);
    els.push(el);
    return [el, ' '];
  }));
  return { button, strip: row && !located ? strip(row) : null, words };
}

// --- "Too much" ----------------------------------------------------------------------------------------------

const flags = new Map();  // session id -> Set of flagged places in its log

/** The flagged lines of a session as this page knows them; a session from the server brings its own list. */
export function flagsOf(s) {
  if (!flags.has(s.id)) flags.set(s.id, new Set());
  const set = flags.get(s.id);
  if (Array.isArray(s.flagged)) {
    set.clear();
    s.flagged.forEach((i) => set.add(i));
    delete s.flagged;  // taken once: later presses are newer than this list
  }
  return set;
}

/** A small flag on a line of the friend, named by its place in the session's log: one press says "that gave
 *  too much", a second takes it back. `words` adds the two words beside the drawing. */
export function flagButton(s, index, { words = false } = {}) {
  const set = flagsOf(s);
  const button = h('button', { type: 'button', class: words ? 'flag worded' : 'flag', title: 'That gave too much',
    'aria-label': 'That gave too much', 'aria-pressed': String(set.has(index)) },
  h('i', { class: 'flag-icon', 'aria-hidden': 'true' }), words ? h('span', { text: 'Too much' }) : null);
  button.addEventListener('click', async () => {
    button.disabled = true;
    const r = await post(`/sessions/${s.id}/flag`, { index });
    button.disabled = false;
    if (!r.ok) return;
    set.clear();
    (r.data.flagged || []).forEach((i) => set.add(i));
    button.setAttribute('aria-pressed', String(set.has(index)));
  });
  return button;
}

/** The summary's "Hints you got": each line the friend said as help, with its step and a flag. Absent when
 *  no help was asked for. */
export function hintsBlock(s) {
  const lines = s.log.map((entry, i) => ({ entry, i, before: s.log[i - 1] }))
    .filter(({ entry, before }) => entry.who === 'friend' && before?.who === 'hint');
  if (!lines.length) return null;
  return h('section', { class: 'hints-got' },
    h('h2', { text: 'Hints you got' }),
    h('ul', { class: 'hints-list' }, lines.map(({ entry, i, before }, n) => h('li', { style: `--n:${n}` },
      h('span', { class: 'steps', role: 'img', 'aria-label': `Help ${before.level} of 4` },
        [1, 2, 3, 4].map((step) => h('i', { class: step <= before.level ? 'used' : '' }))),
      h('span', { class: 'hints-line', text: entry.text }),
      flagButton(s, i, { words: true })))));
}
