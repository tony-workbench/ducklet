// The friend listens out loud: a small reaction when the learner pauses while holding the talk button, and
// the mark beside the friend that moves with the friend's own voice.
// The moment is chosen from the microphone's loudness readings (delivery.js) and nothing else.

import { speak } from './api.js';
import { h, reducedMotion } from './dom.js';

const REACT_KEY = 'studyfriend.reactions';
export const PAUSE_MS = 550;        // the silence that reads as the end of a thought: longer than a gap between words
export const SPEECH_MS = 1200;      // the learner must have said this much since the last pause
export const GAP_MS = 6000;         // at most one reaction in this time
const LATEST_MS = 1500;             // deep into a long silence the moment has passed
const SHORTEST_SOUND_MS = 100;      // a shorter sound is a click, not speech
const QUIET_SHARE = 0.15;           // silence is under this share of the loud level so far (as in delivery.js)
const NOISE_FLOOR = 0.008;
const LOUD_FADE_MS = 20000;         // the loud level is forgotten slowly, so one shout does not deafen the rest
const MURMURS = ['Mm.', 'Mm-hm.', 'Oh?'];
const MURMUR_VOLUME = 0.3;
const ACK_VOLUME = 0.75;          // the answer to a whole message is said to the learner, not under their voice

let on = null;
export function reactionsOn() {
  if (on === null) {
    try { on = localStorage.getItem(REACT_KEY) !== '0'; } catch { on = true; }
  }
  return on;
}

export function setReactions(value) {
  on = !!value;
  try { localStorage.setItem(REACT_KEY, on ? '1' : '0'); } catch { /* private mode */ }
}

export const newListening = () => ({ loud: 0, sound: 0, speech: 0, silence: 0, reacted: false, since: Infinity });

/** One loudness reading further. Changes `state` (from `newListening`) and returns true when this is the
 *  moment to react: the learner has spoken for SPEECH_MS, has now been silent for PAUSE_MS (and not yet for
 *  LATEST_MS), and the last reaction is GAP_MS or more ago. One pause gets one reaction at most. */
export function hearLevel(state, level, ms) {
  const v = Number.isFinite(level) && level > 0 ? level : 0;
  state.loud = Math.max(v, state.loud * Math.exp(-ms / LOUD_FADE_MS));
  state.since += ms;
  if (state.loud >= NOISE_FLOOR && v >= Math.max(NOISE_FLOOR, state.loud * QUIET_SHARE)) {
    state.sound += ms;
    if (state.sound >= SHORTEST_SOUND_MS) {
      if (state.silence >= PAUSE_MS) state.speech = 0;  // a new thought after a real pause
      state.speech += state.silence ? state.sound : ms;
      state.silence = 0;
      state.reacted = false;
    }
    return false;
  }
  state.sound = 0;
  state.silence += ms;
  if (state.reacted || state.silence < PAUSE_MS || state.silence > LATEST_MS) return false;
  if (state.speech < SPEECH_MS || state.since < GAP_MS) return false;
  state.reacted = true;
  state.since = 0;
  return true;
}

/** When the friend would react over a whole row of readings, in ms from its start. A pure function. */
export function reactionTimes(levels, frameMs = 50) {
  const state = newListening();
  const times = [];
  Array.from(levels || []).forEach((level, i) => { if (hearLevel(state, level, frameMs)) times.push(Math.round((i + 1) * frameMs)); });
  return times;
}

// --- the friend's tiny sounds: asked for once per friend, kept in memory -------------------------------

const murmurs = new Map();  // friend id -> promise of the clips that came

function loadMurmurs(friend) {
  if (!murmurs.has(friend)) {
    murmurs.set(friend, Promise.all(MURMURS.map((text) => speak(text, friend))).then((blobs) => blobs.filter(Boolean)));
  }
  return murmurs.get(friend);
}

async function murmur(friend, allowed, volume = MURMUR_VOLUME, pick = null) {
  const clips = await loadMurmurs(friend);
  if (!clips.length || !allowed()) return;
  const url = URL.createObjectURL(clips[pick ?? Math.floor(Math.random() * clips.length)] || clips[0]);
  const sound = new Audio(url);
  sound.volume = volume;
  const done = () => URL.revokeObjectURL(url);
  sound.addEventListener('ended', done);
  sound.addEventListener('error', done);
  sound.play().catch(done);
}

/** A short neutral "Mm." / "Mm-hm." the moment a message is sent, so the friend never meets it with silence
 *  while it thinks. Neutral on purpose: the judgement is not in yet. Only with a voice service. */
export function acknowledge(friend, allowed = () => true) {
  return murmur(friend, allowed, ACK_VOLUME, Math.random() < 0.5 ? 0 : 1);
}

/** Listens along with one hold of the talk button. `react()` shows the reaction and says whether the friend
 *  was free to give one; the sound follows only then, and only when a voice service gave the clips. */
export function listenAlong(friend, react) {
  let state = newListening();
  let last = 0;
  let holding = false;
  return {
    start() {
      state = newListening();
      last = performance.now();
      holding = true;
      if (reactionsOn()) loadMurmurs(friend);
    },
    stop() { holding = false; },
    level(value) {
      const now = performance.now();
      const fire = hearLevel(state, value, now - last);
      last = now;
      if (fire && reactionsOn() && react()) murmur(friend, () => holding);
    },
  };
}

// --- the mark beside the friend --------------------------------------------------------------------------

/** A small sound-wave mark that sits beside the friend, outside the friend's own box. While the friend
 *  speaks its bars follow the loudness of the voice; `heard()` shows it for a moment as a listening
 *  reaction. With reduced motion it is shown still. */
export function voiceMark() {
  const el = h('span', { class: 'voice-mark', 'aria-hidden': 'true', hidden: true }, h('i'), h('i'), h('i'), h('i'));
  let smooth = 0;
  let timer = 0;
  return {
    el,
    /** The voice's loudness now (0 to 1), or null when it has ended. */
    level(value) {
      clearTimeout(timer);
      delete el.dataset.heard;
      el.hidden = value == null;
      if (value == null || reducedMotion()) return;
      smooth += (Math.min(1, value * 4) - smooth) * 0.35;
      el.style.setProperty('--v', smooth.toFixed(3));
    },
    heard() {
      if (!el.hidden && !el.dataset.heard) return;  // the voice has it
      clearTimeout(timer);
      el.style.removeProperty('--v');
      el.hidden = false;
      el.dataset.heard = '1';
      timer = setTimeout(() => { el.hidden = true; delete el.dataset.heard; }, 900);
    },
  };
}
