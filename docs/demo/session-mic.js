// Hold to talk: the microphone while the button is held, the timings of the speech, and its words into the box.
// The recordings stay in this page's memory (replay.js).

import { app, isDemo, transcribe } from './api.js';
import { fromWords, timeSpeech } from './delivery.js';
import { listenAlong } from './reactions.js';
import { mic as words } from './strings-session.js';

const SMALLEST_CLIP = 1200; // bytes: a press shorter than a word holds less
const READY_MS = 6000;

const drop = (stream) => stream?.getTracks().forEach((track) => track.stop());

export class Mic {
  holding = false; // the button is down
  hold = null; // the recording in progress: { recorder, stream, timer }
  spoken = []; // the timings and words of each hold whose words are in the box
  clips = []; // the recording of each of those holds, with its words and their times if the service gave them
  readyTimer = 0;
  listening = new AbortController();

  constructor(live) {
    this.live = live;
    this.ui = live.ui;
    // while the button is held the friend reacts to a pause: a nod, the mark, and a tiny sound with a voice
    this.along = listenAlong(live.s.friend, () => {
      if (!live.friend.react()) return false;
      live.mark.heard();
      return true;
    });
    const { mic } = this.ui;
    for (const type of ['pointerdown', 'keydown']) mic.addEventListener(type, (e) => this.down(e));
    for (const type of ['pointerup', 'pointerleave', 'pointercancel']) mic.addEventListener(type, (e) => this.up(e));
    // on the window: the key may come up after the focus has left the button, or in another window
    const { signal } = this.listening;
    for (const type of ['keyup', 'blur']) window.addEventListener(type, (e) => this.up(e), { signal });
    mic.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  label(state, text) {
    this.ui.mic.classList.toggle('recording', state === 'recording');
    this.ui.mic.classList.toggle('working', state === 'working');
    this.ui.micLabel.textContent = text;
  }

  sayReady() {
    clearTimeout(this.readyTimer);
    this.ui.ready.textContent = words.ready;
    this.ui.ready.hidden = false;
    this.readyTimer = setTimeout(() => {
      this.ui.ready.hidden = true;
    }, READY_MS);
  }

  async down(e) {
    if (e.type === 'keydown' && (e.key !== ' ' || e.repeat)) return;
    e.preventDefault();
    if (isDemo || this.holding || this.hold) return;
    this.holding = true;
    this.live.talk.clearError();
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      this.holding = false;
      if (this.ui.section.isConnected) this.live.talk.fail(words.blocked);
      return;
    }
    if (this.holding && this.ui.section.isConnected) {
      this.record(stream);
      return;
    }
    drop(stream); // the page was left, or the button let go, while the browser asked
    if (this.ui.section.isConnected) this.sayReady();
  }

  record(stream) {
    const chunks = [];
    const recorder = new MediaRecorder(stream);
    recorder.addEventListener('dataavailable', (e) => e.data.size && chunks.push(e.data));
    recorder.addEventListener('stop', () => {
      const timing = this.hold?.timer?.stop();
      this.along.stop();
      this.hold = null;
      drop(stream);
      this.heard(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }), timing);
    });
    recorder.start();
    this.along.start();
    this.hold = { recorder, stream, timer: timeSpeech(stream, this.along.level) };
    this.ui.ready.hidden = true;
    this.label('recording', words.listening);
    this.live.friend.setMood('listening');
  }

  up(e) {
    if (e.type === 'keyup' && e.key !== ' ') return;
    this.holding = false;
    if (this.hold?.recorder.state === 'recording') this.hold.recorder.stop();
  }

  async heard(blob, timing) {
    const { live, ui } = this;
    this.label('', words.hold);
    if (!ui.section.isConnected) return;
    if (blob.size < SMALLEST_CLIP) {
      live.talk.fail(words.nothing);
      return;
    }
    this.label('working', words.writing);
    const r = await transcribe(blob, live.s.id);
    if (!ui.section.isConnected) return;
    this.label('', words.hold);
    if (r.status === 409) {
      app.canTalk = false;
      ui.mic.hidden = true;
    }
    const text = r.ok ? String(r.data.text || '').trim() : '';
    if (text) this.keep(blob, text, r.data.words, timing);
    else if (r.ok) live.talk.fail(words.nothing);
    else live.talk.fail(r.error, r.status === 409 ? null : () => this.heard(blob, timing));
  }

  keep(blob, text, wordTimes, timing) {
    const { box } = this.ui;
    if (!box.value.trim()) this.clear();
    const timed = fromWords(wordTimes) || timing; // word times from the speech service, else the microphone's
    if (timed?.speaking_ms) {
      this.spoken.push({ ...timed, transcript: text });
      this.clips.push({ blob, text, words: wordTimes || null });
    }
    box.value = box.value.trim() ? `${box.value.trimEnd()} ${text}` : text;
    this.live.grow();
    this.live.code?.follow(box.value);
    box.focus();
  }

  clear() {
    this.spoken = [];
    this.clips = [];
  }

  restore(message) {
    this.spoken = [...message.spoken, ...this.spoken];
    this.clips = [...message.clips, ...this.clips];
  }

  /** The button is held: nothing may take the focus away from it now. */
  get active() {
    return this.holding || !!this.hold;
  }

  destroy() {
    this.listening.abort();
    this.holding = false;
    clearTimeout(this.readyTimer);
    this.along.stop();
    this.hold?.timer?.stop();
    drop(this.hold?.stream);
    this.hold = null;
  }
}
