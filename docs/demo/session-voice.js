// The friend's line on the session screen: when it is said, with which face and clip, and what the friend says
// while the line is still being written.

import { speak, voice } from './api.js';
import { pause } from './dom.js';
import { endPhrase } from './sounds.js';
import { sentences, THINK_AFTER_MS, THINK_ALOUD } from './speech.js';

const SETTLE_MS = 3200; // the face a line leaves stays this long before the friend goes back to listening
const SORRY_MS = 5000;
const READING_MS = 2600; // time to read the last line when no voice says it

/** `live.act` counts what the friend is doing: a late clip, voice or timer of an older act does nothing. */
export class Lines {
  settling = 0; // the timer back to listening
  opening = null; // the opener being said while the rest of the line is written: { text, turn, done }
  waiting = false; // a sent message whose line has not come in yet
  thinking = null; // "Hmm, let me think." while it is said, so nothing talks over it
  thinkTimer = 0;
  thoughtAloud = false; // at most once a turn
  thoughts = 0;

  constructor(live) {
    this.live = live;
    this.friend = live.friend;
  }

  here() {
    return this.live.ui.section.isConnected;
  }

  current(my) {
    return my === this.live.act && this.here();
  }

  begin() {
    clearTimeout(this.settling);
    this.friend.idle(false);
    this.live.act += 1;
    return this.live.act;
  }

  rest(my = this.live.act) {
    if (my !== this.live.act || this.live.running) return;
    this.friend.setMood('listening');
    this.friend.idle(true);
  }

  settle(my, ms = SETTLE_MS) {
    clearTimeout(this.settling);
    this.settling = setTimeout(() => this.rest(my), ms);
  }

  /** Acts out the line that has just come in, whichever kind it is. */
  actOut() {
    const { s } = this.live;
    return s.done && s.recap ? this.performEnd() : this.perform();
  }

  /** Says a line one sentence at a time, the next one asked for while the one before is being said, so the first
   *  words come as soon as the first sentence is voiced. */
  async sayLine(my, text, mood) {
    const parts = sentences(text);
    const ask = (i) => (i < parts.length ? voice(parts[i], this.live.s.friend, mood) : null);
    let next = ask(0);
    for (let i = 0; i < parts.length; i += 1) {
      const blob = await next;
      if (!this.current(my)) return;
      next = ask(i + 1);
      if (blob) await this.friend.say(blob, mood);
      if (!this.current(my)) return;
    }
  }

  /** A new line: the hold-back clip if a draft was refused, the voice, the clip, then back to listening. */
  async perform() {
    const my = this.begin();
    const { friend, live } = this;
    const { line, held = [], turn } = live.s;
    friend.setMood(held.length ? 'holdback' : line.mood);
    if (held.length) {
      await friend.play('holdback');
      if (my !== live.act) return;
      friend.setMood(line.mood);
    }
    // the opener said early is not said again; the model's own "got it" after it is left out too (session.py)
    const early = this.opening?.turn === turn && line.opener === this.opening.text ? this.opening : null;
    const after = early ? (line.rest ?? line.text.slice(early.text.length)) : line.text;
    Promise.all([early?.done, this.thinking]).then(() => this.current(my) && this.sayLine(my, after, line.mood));
    this.opening = null;
    this.thinking = null;
    if (line.clip && !(held.length && line.clip === 'holdback') && !early) await friend.play(line.clip);
    if (my === live.act) this.settle(my);
  }

  /** The session is over: the friend's last line, then the recap in its place, one voice after the other. */
  async performEnd() {
    const my = this.begin();
    const { friend, live } = this;
    const { line, friend: who, recap } = live.s;
    friend.setMood(line.mood);
    const voiced = speak(line.text, who, line.mood).then((blob) =>
      blob && this.current(my) ? friend.say(blob, line.mood) : pause(READING_MS),
    );
    if (line.clip) await friend.play(line.clip);
    await voiced;
    if (!this.current(my)) return;
    live.recapOn = true;
    live.draw();
    const blob = await speak(recap, who, line.mood);
    if (blob && this.current(my)) await friend.say(blob, line.mood);
    if (!this.current(my)) return;
    endPhrase();
    this.settle(my);
  }

  /** The opener ("Oh, got it.") of a line still being written, said as soon as the judgement is in. Its promise
   *  ends when it has been said; `perform` then says only the rest. */
  sayOpener(text) {
    const { friend: who, turn } = this.live.s;
    clearTimeout(this.thinkTimer);
    const done = Promise.all([voice(text, who, 'gotit'), this.thinking])
      .then(([blob]) => (blob && this.here() && this.live.s.turn === turn ? this.friend.say(blob, 'gotit') : null))
      .then(() => this.thinkLater(THINK_AFTER_MS));
    this.opening = { text, turn, done };
  }

  /** When the friend has said nothing for `ms` while the line is still being written, it says it is thinking.
   *  Fixed words: nothing about the lesson. */
  thinkLater(ms) {
    clearTimeout(this.thinkTimer);
    this.thinkTimer = setTimeout(() => {
      if (!this.waiting || this.thoughtAloud || !this.here()) return;
      this.thoughtAloud = true;
      const text = THINK_ALOUD[this.thoughts++ % THINK_ALOUD.length];
      this.thinking = voice(text, this.live.s.friend, 'thinking').then((blob) =>
        blob && this.waiting && this.here() ? this.friend.say(blob, 'thinking') : null,
      );
    }, ms);
  }

  /** A message is on its way: the friend looks up and thinks. */
  think() {
    this.begin();
    this.friend.stop();
    this.friend.quiet();
    this.friend.setMood('thinking');
    Object.assign(this, { waiting: true, thoughtAloud: false, thinking: null, opening: null });
  }

  lineIn() {
    this.waiting = false;
    clearTimeout(this.thinkTimer);
  }

  sorry() {
    this.lineIn();
    const my = this.begin();
    this.friend.setMood('sorry');
    this.settle(my, SORRY_MS);
  }

  destroy() {
    this.lineIn();
    this.live.act += 1;
    clearTimeout(this.settling);
  }
}
