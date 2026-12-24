// Cue sounds and a quiet room tone, played with Web Audio. A chime when a point becomes clear, a three-note
// phrase when the session ends, and a room tone while the learner explains. Each comes from its file in
// assets/sounds/ (made by scripts/make_sounds.py and listed in sounds.json) when that file is there and plays;
// otherwise it is made here: sine notes, and filtered noise for the room. Nothing sounds before the first
// press or key, and the friend's voice comes first: while it plays, cues are skipped or faded out and the room
// tone drops.

import { keep, recall } from './kept.js';
import { voicesPlaying, whenVoicePlays } from './voice-count.js';

export const SOUND_MODES = ['off', 'cues', 'room'];
const MODE_KEY = 'ducklet.sounds';
const CUE_LEVEL = 0.05; // peak gain of one note, of 1
const ROOM_LEVEL = 0.05; // of white noise before the filter: what passes is far quieter
const ROOM_UNDER_VOICE = 0.25; // the share of the room tone left while the friend speaks
const CHIME = [
  [880, 0, 0.5],
  [1320, 0.07, 0.4],
]; // [Hz, starts after s, rings for s]
const PHRASE = [
  [523.25, 0, 0.6],
  [659.25, 0.16, 0.6],
  [783.99, 0.32, 0.9],
];
// A file is played as loud as the sound made here: a cue at the peak its notes reach together, the room at
// the loudness (RMS) of the filtered noise, per unit of ROOM_LEVEL.
const FILE_PEAK = { chime: 0.068, end: 0.058 };
const ROOM_RMS = 0.105;
const SOUND_DIR = 'assets/sounds/';
const SOUND_FILES = ['chime', 'end', 'room'];

let mode = null;
let context = null;
let cues = null; // gain all cue notes pass through: it fades them out when the voice starts
let room = null; // {gain} once the room tone runs
let touched = false; // the learner has pressed or typed: the browser now lets the page make sound
let roomWanted = false;
let busyUntil = 0; // context time until which the last cue rings: no second cue over it
let phraseWaits = false;
let files = null; // {name: {buffer, gain, start, end}} of the files that decoded, filled in once the context is made

export function soundMode() {
  if (mode) return mode;
  const kept = recall(MODE_KEY);
  mode = SOUND_MODES.includes(kept) ? kept : 'cues';
  return mode;
}

export function setSoundMode(next) {
  mode = SOUND_MODES.includes(next) ? next : 'cues';
  keep(MODE_KEY, mode);
  tuneRoom();
}

/** What the module is doing now, for the checks: nothing here can be heard by a test. */
export const soundState = () => ({
  mode: soundMode(),
  touched,
  context: !!context,
  room: !!room,
  voices: voicesPlaying(),
  roomLevel: room ? room.level : 0,
  files: files ? Object.keys(files).sort() : [],
  roomFromFile: !!room?.fromFile,
});

function onTouch() {
  touched = true;
  window.removeEventListener('pointerdown', onTouch, true);
  window.removeEventListener('keydown', onTouch, true);
  tuneRoom();
}
window.addEventListener('pointerdown', onTouch, true);
window.addEventListener('keydown', onTouch, true);
document.addEventListener('visibilitychange', () => tuneRoom());

/** The audio context, made on first use after a press or key. Null before that and where Web Audio is missing. */
function audio() {
  if (context) return context;
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!touched || !Context) return null;
  try {
    context = new Context();
    cues = context.createGain();
    cues.connect(context.destination);
  } catch {
    context = null;
  }
  if (context) loadFiles(context);
  return context;
}

/** One sound file, decoded. Null when it is missing, does not decode or is silent: that sound is made here. */
async function fetchSound(ctx, name) {
  try {
    const res = await fetch(`${SOUND_DIR}${name}.mp3`);
    return res.ok ? measure(await ctx.decodeAudioData(await res.arrayBuffer()), name) : null;
  } catch {
    return null;
  }
}

/** Fetches the listed sound files once. */
async function loadFiles(ctx) {
  files = {};
  let names = [];
  try {
    const res = await fetch(`${SOUND_DIR}sounds.json`, { cache: 'no-store' });
    if (res.ok) names = await res.json();
  } catch {
    /* no list: every sound is made here */
  }
  if (!Array.isArray(names)) return;
  const known = names.filter((name) => SOUND_FILES.includes(name));
  const found = await Promise.all(known.map((name) => fetchSound(ctx, name)));
  known.forEach((name, i) => found[i] && Object.assign(files, { [name]: found[i] }));
  if (files.room && room && !room.fromFile) swapRoom(ctx);
}

/** The gain that matches a decoded file to the sound made here, and the part of it between the silence an MP3
 * file carries at its start and end. Null for a file with nothing in it. */
function measure(buffer, name) {
  const channels = Array.from({ length: buffer.numberOfChannels }, (_, i) => buffer.getChannelData(i));
  const quiet = 0.0005;
  let start = buffer.length,
    end = 0,
    peak = 0,
    sum = 0;
  for (const data of channels) {
    for (let i = 0; i < data.length; i += 1) {
      const v = Math.abs(data[i]);
      if (v > quiet) {
        start = Math.min(start, i);
        end = Math.max(end, i + 1);
      }
      peak = Math.max(peak, v);
    }
  }
  if (end - start < buffer.sampleRate * 0.05) return null;
  for (const data of channels) for (let i = start; i < end; i += 1) sum += data[i] * data[i];
  const rms = Math.sqrt(sum / ((end - start) * channels.length));
  const gain = name === 'room' ? ROOM_RMS / rms : FILE_PEAK[name] / peak;
  return { buffer, gain, start: start / buffer.sampleRate, end: end / buffer.sampleRate };
}

let ringing = []; // the cue sources still sounding, so the end phrase can cut a chime short

/** Plays a decoded file as a cue. Returns the context time at which it has rung out. */
function playFile(ctx, sound, now) {
  const source = ctx.createBufferSource();
  ringing.push(source);
  source.addEventListener('ended', () => {
    ringing = ringing.filter((s) => s !== source);
  });
  const level = ctx.createGain();
  source.buffer = sound.buffer;
  level.gain.value = sound.gain;
  source.connect(level).connect(cues);
  source.start(now, sound.start, sound.end - sound.start);
  return now + sound.end - sound.start;
}

function notes(list, name) {
  const ctx = soundMode() === 'off' || voicesPlaying() ? null : audio();
  if (!ctx) return false;
  ctx.resume().catch(() => {});
  const now = ctx.currentTime;
  if (now < busyUntil) return false;
  cues.gain.cancelScheduledValues(now);
  cues.gain.setValueAtTime(1, now);
  if (files?.[name]) {
    busyUntil = playFile(ctx, files[name], now) - 0.15;
    return true;
  }
  busyUntil = Math.max(...list.map((note) => playNote(ctx, note, now))) - 0.15;
  return true;
}

/** One sine note. Returns the context time at which it has rung out. */
function playNote(ctx, [hz, after, rings], now) {
  const tone = ctx.createOscillator();
  const level = ctx.createGain();
  tone.type = 'sine';
  tone.frequency.value = hz;
  level.gain.setValueAtTime(0, now + after);
  level.gain.linearRampToValueAtTime(CUE_LEVEL, now + after + 0.012);
  level.gain.exponentialRampToValueAtTime(0.0001, now + after + rings);
  tone.connect(level).connect(cues);
  ringing.push(tone);
  tone.addEventListener('ended', () => {
    ringing = ringing.filter((s) => s !== tone);
  });
  tone.start(now + after);
  tone.stop(now + after + rings + 0.02);
  return now + after + rings;
}

/** A point became clear. Returns whether it sounded. */
export const chime = () => notes(CHIME, 'chime');

/** The session is over. When the friend is speaking, it waits for the end of the line. */
export function endPhrase() {
  if (voicesPlaying()) {
    phraseWaits = soundMode() !== 'off';
    return false;
  }
  busyUntil = 0; // it takes the place of a chime that began with it
  for (const source of ringing) {
    try {
      source.stop();
    } catch {
      /* not started */
    }
  }
  ringing = [];
  return notes(PHRASE, 'end');
}

/** The room tone is wanted from here (the learner is explaining) or no longer. It plays only in the mode "room". */
export function roomTone(on) {
  roomWanted = !!on;
  if (!on) phraseWaits = false;
  tuneRoom();
}

whenVoicePlays((on) => {
  if (on && context) {
    const now = context.currentTime;
    cues.gain.cancelScheduledValues(now);
    cues.gain.setTargetAtTime(0, now, 0.03);
    busyUntil = 0;
  }
  tuneRoom();
  if (!voicesPlaying() && phraseWaits) {
    phraseWaits = false;
    endPhrase();
  }
});

function tuneRoom() {
  const wanted = roomWanted && soundMode() === 'room' && !document.hidden;
  if (!room && !wanted) return;
  const ctx = audio();
  if (!ctx) return;
  if (!room) room = startRoom(ctx);
  if (wanted) ctx.resume().catch(() => {});
  room.level = wanted ? ROOM_LEVEL * (voicesPlaying() ? ROOM_UNDER_VOICE : 1) : 0;
  room.gain.gain.setTargetAtTime(room.level, ctx.currentTime, wanted ? 0.6 : 0.2);
}

/** The room tone: its file on a loop, or four seconds of noise on a loop with everything above a low hum
 * filtered away. */
function startRoom(ctx) {
  const gain = ctx.createGain();
  gain.gain.value = 0;
  gain.connect(ctx.destination);
  const tone = { gain, level: 0, source: null, fromFile: false };
  feedRoom(ctx, tone);
  return tone;
}

/** The file arrived after the room tone began from noise: the file takes over under the same level. */
function swapRoom(ctx) {
  try {
    room.source.stop();
  } catch {
    /* already stopped */
  }
  room.source.disconnect();
  feedRoom(ctx, room);
}

function feedRoom(ctx, tone) {
  const sound = files?.room;
  if (sound) {
    const source = ctx.createBufferSource();
    const trim = ctx.createGain();
    source.buffer = sound.buffer;
    source.loop = true;
    source.loopStart = sound.start;
    source.loopEnd = sound.end;
    trim.gain.value = sound.gain;
    source.connect(trim).connect(tone.gain);
    source.start(0, sound.start);
    Object.assign(tone, { source, fromFile: true });
    return;
  }
  const buffer = ctx.createBuffer(1, ctx.sampleRate * 4, ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i += 1) samples[i] = Math.random() * 2 - 1;
  const noise = ctx.createBufferSource();
  noise.buffer = buffer;
  noise.loop = true;
  const low = ctx.createBiquadFilter();
  low.type = 'lowpass';
  low.frequency.value = 420;
  low.Q.value = 0.3;
  const lower = ctx.createBiquadFilter();
  lower.type = 'lowpass';
  lower.frequency.value = 900;
  noise.connect(low).connect(lower).connect(tone.gain);
  noise.start();
  Object.assign(tone, { source: noise, fromFile: false });
}
