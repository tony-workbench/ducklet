// Saying something on the session screen: the message, the friend's line for it, and the end of the session.
//
// The learner can always answer: what is sent while a line is still being written goes out right after it. A lost
// answer never loses a turn: the page asks the server again, says so meanwhile, and goes on from what it holds.

import { get, isDemo, post } from './api.js';
import { pause } from './dom.js';
import { working } from './parts.js';
import { MAX_MESSAGE, over } from './limits.js';
import { acknowledge } from './reactions.js';
import { keepTurn } from './replay.js';
import { THINK_BEFORE_JUDGED_MS, THINK_NO_OPENER_MS } from './speech.js';
import { common } from './strings.js';
import { session as words } from './strings-session.js';

const SENT_MS = 1200; // Send says "Sent" for this long
const ASK_AGAIN_MS = 20000; // after a lost answer the server is asked again for this long, then "Try again" is offered
const FIRST_WAIT_MS = 1000; //   first after this, then each wait is twice as long,
const LONGEST_WAIT_MS = 4000; //   up to this

const newId = () => crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');

/** The answer never came. */
const lost = (r) => !r.ok && [0, 502, 504].includes(r.status);

/** The server is there, and another message of this session waits for its line, or the session is over. */
const refused = (r) => r.status === 409 && ['busy', 'session_over'].includes(r.code);

/** Two messages sent while a line was on its way become one. */
const joined = (a, b) => ({
  text: `${a.text} ${b.text}`,
  spoken: [...a.spoken, ...b.spoken],
  clips: [...a.clips, ...b.clips],
});

export class Talk {
  queued = null; // a message waiting for the friend's line: { text, spoken, clips }
  endAfter = false; // "I'm done" was pressed while a line was on its way
  ending = false; // the session is being ended: nothing more can be sent, what is typed stays in the box
  submission = null; // the message being sent, with its id: a resend keeps the id, so it counts once
  unsure = []; // messages given up and changed since: the server may have taken one of them
  again = null; // what "Try again" does
  sentTimer = 0;

  constructor(live) {
    this.live = live;
    this.ui = live.ui;
    this.ui.retry.addEventListener('click', () => {
      this.clearError();
      this.again?.();
    });
  }

  here() {
    return this.ui.section.isConnected;
  }

  /** While a request runs. The box, Send and the microphone stay open: a message sent now is queued. */
  running(on) {
    this.live.running = on;
    this.ui.section.classList.toggle('busy', on);
  }

  /** The dots in the friend's bubble: only while a line is really being written. */
  dots(on) {
    this.ui.bubble.classList.toggle('waiting', on);
    this.ui.dots.set(on);
  }

  clearError() {
    this.ui.error.show('');
    this.ui.retry.hidden = true;
  }

  /** Something failed: one line, the friend's sorry face, and Try again when there is something to repeat. */
  fail(message, repeat = null) {
    this.dots(false);
    if (this.endAfter) this.ui.done.textContent = words.done; // the end waits until it is pressed again
    this.endAfter = false;
    this.again = repeat;
    this.ui.error.show(message);
    this.ui.retry.hidden = !repeat;
    this.live.lines.sorry();
  }

  // --- a message -------------------------------------------------------------------------------------------

  send() {
    const { live, ui } = this;
    if (live.s.done || this.ending) return;
    const text = ui.box.value.trim();
    if (!text) {
      ui.box.focus();
      return;
    }
    const extra = over(text, MAX_MESSAGE);
    if (extra) {
      ui.error.show(common.tooLong(extra));
      return;
    }
    const message = this.take(text);
    if (!live.running && !live.s.pending) {
      this.submit(message);
      return;
    }
    this.queue(this.queued ? joined(this.queued, message) : message);
    if (!live.running) this.reply(); // the last line never came: that first
  }

  queue(message) {
    this.queued = message;
    this.ui.next.textContent = message ? common.sayNext(message.text) : '';
    this.ui.next.hidden = !message;
  }

  take(text) {
    const { mic } = this.live;
    const message = { text, spoken: mic.spoken, clips: mic.clips };
    this.ui.box.value = '';
    this.live.grow();
    mic.clear();
    return message;
  }

  /** Puts the message that did not get through back in the box, before anything typed since. */
  putBack(message = this.submission) {
    const { live, ui } = this;
    ui.box.value = [message.text, ui.box.value.trim()].filter(Boolean).join(' ');
    live.mic.restore(message);
    live.grow();
  }

  /** Two steps: the judgement comes first and fills in the thoughts, the friend's line follows. */
  async submit(message) {
    const { live, ui } = this;
    const before = this.submission;
    const resend = before?.text === message.text;
    if (before && !resend) this.unsure.push(before);
    this.submission = { ...message, id: resend ? before.id : newId() };
    this.clearError();
    this.running(true);
    clearTimeout(this.sentTimer);
    const restore = working(ui.send, common.sending);
    live.lines.think();
    this.dots(true);
    acknowledge(live.s.friend, () => live.running);
    live.lines.thinkLater(THINK_BEFORE_JUDGED_MS); // the opener usually comes first: only a slow judgement gets it
    live.sentAt = performance.now();
    const r = await this.postSay();
    if (!this.here()) return;
    restore(r.ok ? common.sent : common.send);
    if (r.ok) {
      this.sentTimer = setTimeout(() => {
        ui.send.textContent = common.send;
      }, SENT_MS);
      this.judged(r.data);
      return;
    }
    if (refused(r) && (await this.takenEarlier())) return;
    if (!this.here()) return;
    this.running(false);
    this.putBack();
    this.fail(r.error, () => (refused(r) ? this.sendAfter() : this.send()));
  }

  /** The message was refused because an earlier one, changed since, had been taken after all: that turn is shown, and
   *  the message goes out after its line. */
  async takenEarlier() {
    if (!this.unsure.length) return false;
    const now = await get(`/sessions/${this.live.s.id}`);
    const first = now.ok && this.unsure.find((m) => now.data.requests?.includes(m.id));
    if (!first || !this.here()) return false;
    const { text, spoken, clips } = this.submission;
    const rest = {
      text,
      spoken: spoken.filter((one) => !first.spoken.includes(one)), // what was said out loud counts with the first
      clips: clips.filter((one) => !first.clips.includes(one)),
    };
    this.queue(this.queued ? joined(rest, this.queued) : rest);
    this.submission = first;
    this.judged(now.data);
    return true;
  }

  /** "Try again" when a message from another window was in the way: what became of that comes first. */
  async sendAfter() {
    const { live } = this;
    const now = await get(`/sessions/${live.s.id}`);
    if (!this.here()) return;
    if (now.ok && !live.running) {
      live.set(now.data);
      live.draw();
    }
    this.send();
  }

  /** Only the words change: many screen readers miss a line that is shown and filled at once. */
  asking(on) {
    this.ui.asking.textContent = on ? words.asking : '';
  }

  /** One request of the session, asked again when its answer is lost. `held`: what the server keeps of the session
   *  shows that the request was done. Asking again is safe: the server does the same request once, and a repeat waits
   *  for the first one to end. */
  async settle(request, held) {
    let r = await request();
    if (!lost(r) || isDemo) return r;
    const until = Date.now() + ASK_AGAIN_MS;
    this.asking(true);
    for (let wait = FIRST_WAIT_MS; lost(r) && this.here(); wait = Math.min(2 * wait, LONGEST_WAIT_MS)) {
      const now = await get(`/sessions/${this.live.s.id}`);
      if (now.ok && held(now.data)) r = now;
      else {
        if (r.code === 'timeout' || Date.now() + wait > until) break;
        await pause(wait);
        if (now.ok && this.here()) r = await request(); // only once the server is there
      }
    }
    this.asking(false);
    return r;
  }

  /** A message said out loud carries its timings (delivery.js): numbers, never the recording. */
  async postSay() {
    const { s } = this.live;
    const { text, spoken, id } = this.submission;
    const body = { text, two_step: true, request_id: id, ...(spoken.length ? { spoken } : {}) };
    return this.settle(
      () => post(`/sessions/${s.id}/say`, body),
      (now) => !!now.requests?.includes(id),
    );
  }

  judged(data) {
    const { live } = this;
    this.unsure = [];
    if (data.again) {
      // the message could not be judged: the friend asks for it again, the words stay in the box
      this.putBack();
      this.submission = null;
      live.set(data);
      this.showReply();
      if (data.trouble) this.ui.error.show(data.trouble);
      return;
    }
    keepTurn(live.s.id, data.turn, this.submission.clips); // the recordings stay in this page's memory (replay.js)
    this.submission = null;
    live.hintAway = false;
    live.map.close();
    live.set(data);
    if (!live.s.pending) {
      this.showReply();
      return;
    }
    live.opener = live.s.opener || '';
    if (live.opener)
      live.lines.sayOpener(live.opener); // "got it" now, the rest when written
    else live.lines.thinkLater(THINK_NO_OPENER_MS); // the line is seconds away: the friend says it is thinking
    live.draw();
    this.reply();
  }

  // --- the friend's line --------------------------------------------------------------------------------------

  /** Fetches the friend's line for a judged turn. */
  async reply() {
    const { live } = this;
    this.clearError();
    this.running(true);
    this.dots(true);
    if (!live.lines.opening) live.friend.setMood('thinking');
    const r = await this.settle(
      () => post(`/sessions/${live.s.id}/reply`),
      (now) => !now.pending,
    );
    if (!this.here()) return;
    if (r.ok) {
      live.set(r.data);
      this.showReply();
      return;
    }
    this.running(false);
    live.opener = '';
    live.draw();
    this.fail(r.error, () => this.reply());
  }

  showReply() {
    const { live, ui } = this;
    live.lines.lineIn();
    this.dots(false);
    this.running(false);
    live.opener = '';
    live.draw();
    live.onScreen();
    live.lines.actOut();
    if (live.s.done) {
      if (this.queued) this.tooLate();
      return;
    }
    this.goOn();
    if (!live.running && !live.mic.active) ui.box.focus({ preventScroll: true });
  }

  /** The session ended before the waiting message could go out: its words stay on show, to be read and copied. */
  tooLate() {
    const { ui } = this;
    this.putBack(this.queued);
    this.queue(null);
    ui.form.hidden = false;
    ui.box.readOnly = true;
    ui.send.hidden = true;
    ui.mic.hidden = true;
    ui.error.show(words.tooLate);
  }

  /** What the learner did while the line was on its way comes now. */
  goOn() {
    const message = this.queued;
    if (message) {
      this.queue(null);
      this.submit(message);
    } else if (this.endAfter) this.finish();
  }

  /** While the session is being ended Send is closed, not silent. */
  close(on) {
    this.ending = on;
    this.running(on);
    this.ui.send.disabled = on;
  }

  async finish() {
    const { live, ui } = this;
    ui.done.textContent = words.finishing;
    if (this.ending) return;
    this.endAfter = live.running;
    if (live.running) return;
    this.clearError();
    this.close(true);
    const r = await post(`/sessions/${live.s.id}/finish`);
    if (!this.here()) return;
    this.close(false);
    ui.done.textContent = words.done;
    if (!r.ok) {
      this.fail(r.error, () => this.finish());
      return;
    }
    live.map.close();
    live.set(r.data);
    live.draw();
    live.lines.actOut(); // the friend's last line and the recap; the button under them opens the summary
  }
}
