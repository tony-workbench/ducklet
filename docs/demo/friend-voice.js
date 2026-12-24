// One line of the friend's voice: the sound, its loudness on every frame, and a watch that ends a line that
// stopped coming.

import { watchProgress } from './friend-clips.js';
import { voicePlays } from './voice-count.js';

const STALLED_MS = 30_000; // a line still being made can pause for a while; one that never comes is given up

let context = null;

/** What measures how loud a sound is right now (0 to 1). Without Web Audio it is always a little loud, so the
 *  mouth still opens and closes. */
function loudness(audio) {
  try {
    const Context = window.AudioContext || window.webkitAudioContext;
    context = context || new Context();
    context.resume();
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    const samples = new Uint8Array(analyser.fftSize);
    context.createMediaElementSource(audio).connect(analyser).connect(context.destination);
    return () => {
      analyser.getByteTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += (v - 128) * (v - 128);
      return Math.sqrt(sum / samples.length) / 128;
    };
  } catch {
    return () => 0.1;
  }
}

/** Plays `source`: a blob, or a URL of a line still being made (api.js voice). `onFrame(level, left)` runs on
 *  every frame with the loudness and the seconds left. `ended` resolves to why it is over: 'ended', 'stopped',
 *  'refused', 'error' or 'stalled'. */
export function playVoice(source, { onStart, onFrame }) {
  const made = typeof source !== 'string';
  const url = made ? URL.createObjectURL(source) : source;
  const audio = new Audio(url);
  const level = loudness(audio);
  let frame = 0;
  let over = false;
  let finish;
  const ended = new Promise((resolve) => {
    finish = resolve;
  });
  const end = (why) => {
    if (over) return;
    over = true;
    cancelAnimationFrame(frame);
    unwatch();
    audio.pause();
    if (made) URL.revokeObjectURL(url);
    voicePlays(false);
    finish(why);
  };
  const unwatch = watchProgress(audio, () => end('stalled'), STALLED_MS);
  const tick = (now) => {
    frame = requestAnimationFrame(tick);
    onFrame(now, level(), audio.duration - audio.currentTime);
  };
  voicePlays(true);
  audio.addEventListener('ended', () => end('ended'));
  let asked = false;
  const start = () =>
    audio.play().then(
      () => {
        if (over) return;
        onStart();
        frame = requestAnimationFrame(tick);
      },
      () => asked || audio.error || end('refused'), // a sound that did not load has its own event
    );
  audio.addEventListener('error', () => {
    if (over || asked || made) return end('error');
    asked = true; // a file can get lost on the way: once more
    audio.load();
    return start();
  });
  start();
  return { stop: () => end('stopped'), ended };
}
