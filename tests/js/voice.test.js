// A line of the friend's voice whose sound file fails.

import './page.js';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { playVoice } from '../../src/ducklet/ui/friend-voice.js';

/** Plays a line with a sound that does nothing by itself, and counts how often it is asked to play. */
function line() {
  const sound = Object.assign(new EventTarget(), {
    plays: 0,
    currentTime: 0,
    load() {},
    pause() {},
    play() {
      this.plays += 1;
      return new Promise(() => {});
    },
  });
  globalThis.Audio = function Audio() {
    return sound;
  };
  globalThis.requestAnimationFrame ??= () => 0;
  globalThis.cancelAnimationFrame ??= () => {};
  return { sound, ...playVoice('line.mp3', { onStart() {}, onFrame() {} }) };
}

const fails = (sound) => sound.dispatchEvent(new Event('error'));

test('a sound that fails is asked for once more, then given up', async () => {
  const { sound, ended } = line();
  fails(sound);
  assert.equal(sound.plays, 2);
  fails(sound);
  assert.equal(await ended, 'error');
  assert.equal(sound.plays, 2);
});

test('a line that was stopped does not come back when its sound fails afterwards', async () => {
  const { sound, stop, ended } = line();
  stop();
  fails(sound);
  assert.equal(await ended, 'stopped');
  assert.equal(sound.plays, 1);
});
