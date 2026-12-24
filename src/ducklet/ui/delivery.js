// Timing of a spoken turn, measured on the microphone stream while the talk button is held: when the
// learner was speaking and where the silences were. Only these numbers leave this file. No audio is kept
// or sent by it, and nothing here looks at how a voice sounds.

import { SHORTEST_PAUSE_MS } from './limits.js'; // a shorter silence is the stop inside a word or between two words

export const FRAME_MS = 50; // one loudness reading every 50 ms
const SHORTEST_SOUND_MS = 100; // a shorter sound is a click or a bump, not speech
const QUIET_SHARE = 0.15; // silence is anything under this share of the recording's own loud level,
const LOUD_PERCENTILE = 0.9; //   which is the level 90% of the readings stay under: any microphone gain works
const NOISE_FLOOR = 0.008; // a recording that never gets louder than this holds no speech

/** The stretches of `sound` between two places that are all `wanted`: [start, length] pairs. */
function runs(sound, wanted, from, to) {
  const found = [];
  let start = -1;
  for (let i = from; i <= to + 1; i += 1) {
    const on = i <= to && sound[i] === wanted;
    if (on && start < 0) start = i;
    if (!on && start >= 0) {
      found.push([start, i - start]);
      start = -1;
    }
  }
  return found;
}

/** Where the pauses are in a row of loudness readings. A pure function: no microphone needed.
 *
 *  `levels` holds one reading per frame (the RMS of the samples, 0 to 1), `frameMs` is a frame's length.
 *  Returns {speaking_ms, pauses: [{start_ms, length_ms}]}: the time from the first sound to the last, and
 *  the silences of `shortestPauseMs` or more inside it, counted from the first sound. Silence before the
 *  first sound and after the last is not a pause. Without any speech, speaking_ms is 0.
 *  With a `transcript` added this is one entry of the server's turn timings (delivery.py). */
export function findPauses(levels, frameMs = FRAME_MS, shortestPauseMs = SHORTEST_PAUSE_MS) {
  const none = { speaking_ms: 0, pauses: [] };
  const readings = Array.from(levels || [], (v) => (Number.isFinite(v) && v > 0 ? v : 0));
  if (!readings.length || !(frameMs > 0)) return none;
  const sorted = [...readings].sort((a, b) => a - b);
  const loud = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * LOUD_PERCENTILE))];
  if (loud < NOISE_FLOOR) return none;
  const quiet = Math.max(NOISE_FLOOR, loud * QUIET_SHARE);
  const sound = readings.map((v) => v >= quiet);

  // runs of sound that are too short to be speech count as silence
  for (const [start, length] of runs(sound, true, 0, sound.length - 1)) {
    if (length * frameMs < SHORTEST_SOUND_MS) sound.fill(false, start, start + length);
  }

  const first = sound.indexOf(true);
  if (first < 0) return none;
  const last = sound.lastIndexOf(true);
  const pauses = runs(sound, false, first, last)
    .filter(([, length]) => length * frameMs >= shortestPauseMs)
    .map(([start, length]) => ({
      start_ms: Math.round((start - first) * frameMs),
      length_ms: Math.round(length * frameMs),
    }));
  return { speaking_ms: Math.round((last - first + 1) * frameMs), pauses };
}

/** The same timings from word times, when the speech service gives them (`words` of /transcribe:
 *  [{word, start, end}] in seconds). A gap of `shortestPauseMs` or more between two words is a pause.
 *  Returns null when there are no usable word times, so the caller keeps the microphone's own timing. */
export function fromWords(words, shortestPauseMs = SHORTEST_PAUSE_MS) {
  const timed = (Array.isArray(words) ? words : [])
    .filter((w) => w && Number.isFinite(w.start) && Number.isFinite(w.end) && w.end >= w.start && w.start >= 0)
    .sort((a, b) => a.start - b.start);
  if (!timed.length) return null;
  const first = timed[0].start;
  const pauses = [];
  let end = timed[0].end;
  for (const w of timed.slice(1)) {
    const gap = Math.round((w.start - end) * 1000);
    if (gap >= shortestPauseMs) pauses.push({ start_ms: Math.round((end - first) * 1000), length_ms: gap });
    end = Math.max(end, w.end);
  }
  return { speaking_ms: Math.round((end - first) * 1000), pauses };
}

/** Reads the loudness of a microphone stream every FRAME_MS until `stop()`, which returns what
 *  `findPauses` found. Web Audio only reads the stream here; it is connected to nothing that plays or
 *  records. Returns null where Web Audio is missing: the turn then simply carries no timings.
 *  `onLevel`, when given, gets every reading as it is taken (reactions.js listens along with it). */
export function timeSpeech(stream, onLevel = null) {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return null;
  let context;
  try {
    context = new Context();
    context.resume().catch(() => {}); // a context made after the press may start suspended
    const analyser = context.createAnalyser();
    analyser.fftSize = 2048;
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const levels = [];
    const started = performance.now();
    const timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += v * v;
      levels.push(Math.sqrt(sum / samples.length));
      onLevel?.(levels[levels.length - 1]);
    }, FRAME_MS);
    return {
      stop() {
        clearInterval(timer);
        const elapsed = performance.now() - started;
        context.close().catch(() => {});
        // a busy page reads late: the frame length is what the readings really covered
        return findPauses(levels, levels.length ? elapsed / levels.length : FRAME_MS);
      },
    };
  } catch {
    context?.close().catch(() => {});
    return null;
  }
}
