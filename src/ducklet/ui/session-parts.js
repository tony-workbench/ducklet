// The parts of the session screen: what the page may call a point, a thought bubble, and the layout.

import { app, isDemo } from './api.js';
import { stepsStrip } from './steps.js';
import { h, quoted, setText, showsMore } from './dom.js';
import { button, errorLine, thinkingDots } from './parts.js';
import { common } from './strings.js';
import { hint as hintWords, mic as micWords, points as words, session as sessionWords } from './strings-session.js';

const LONGEST_NAME = 36; // characters of the learner's words on a bubble

/** The first few words of what the learner said, cut at a word. */
function inTheirWords(point) {
  let said = String(point.label || '').trim();
  if (!said) {
    const all = String(point.quote || '')
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    said = all.slice(0, 5).join(' ') + (all.length > 5 ? '…' : '');
  }
  if (said.length <= LONGEST_NAME) return said;
  const cut = said
    .slice(0, LONGEST_NAME - 2)
    .replace(/\s+\S*$/, '')
    .replace(/[\s,.;:…]+$/, '');
  return `${cut}…`;
}

/** What the page may call a point. Its name only once it is clear, or when the session is over: many names hold
 *  the very words the learner must find. Before that a vague or wrong point goes by a few of the learner's own
 *  words (`label`, or the start of `quote` when there is no label). This rule holds whatever the data contains.
 *  Returns {name} or {said} or {}. */
export function called(point, done = false) {
  if (point.name && (point.status === 'clear' || done)) return { name: point.name };
  if (point.status !== 'vague' && point.status !== 'wrong') return {};
  const said = inTheirWords(point);
  return { said: said ? quoted(said) : words.something };
}

/** A thought bubble for one point: its name and, in words, what the friend makes of it so far. A press opens a
 *  note on it. A point not heard yet and not named is a quiet empty dot. */
export function bubble(point) {
  const label = h('span', { class: 'bubble-name' });
  const state = h('span', { class: 'bubble-words' });
  const steps = [1, 2, 3, 4].map(() => h('i'));
  const el = h(
    'button',
    { type: 'button', class: 'bubble', 'aria-expanded': 'false' },
    label,
    h('span', { class: 'bubble-state' }, state, h('span', { class: 'steps', 'aria-hidden': 'true' }, steps)),
  );
  const update = (p) => {
    const { name, said } = called(p);
    const own = name || said || '';
    Object.assign(el.dataset, { status: p.status, hint: String(p.hint || 0), named: own ? '1' : '0' });
    setText(label, own || (p.status === 'unseen' ? '' : '?'));
    label.classList.toggle('said', !name && !!said);
    const phrase = p.status === 'unseen' ? '' : words[p.status];
    state.textContent = p.status === 'clear' ? `✓ ${phrase}` : phrase;
    steps.forEach((step, i) => step.classList.toggle('used', i < p.hint));
    const helped = p.hint ? words.helpUsed(p.hint) : '';
    el.setAttribute('aria-label', `${own || words.unnamed}: ${words[p.status]}${helped}`);
  };
  update(point);
  return { el, update };
}

const canRecord = () =>
  !isDemo && app.canTalk && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined';

/** The friend's bubble: their words and, while they think, the dots. What can be pressed stands under it. */
function laySpeech(who) {
  const ui = {
    lineText: h('p', { class: 'speech-text' }),
    dots: thinkingDots(common.thinking(who), { on: false }),
    held: h('p', { class: 'held-note', hidden: true }),
    flagRow: h('p', { class: 'speech-flag', hidden: true }), // under a line said as help: "Too much"
  };
  ui.bubble = h('div', { class: 'speech', 'aria-live': 'polite' }, ui.lineText, ui.dots.el);
  ui.speech = h('div', { class: 's-speech' }, ui.bubble, h('div', { class: 'speech-under' }, ui.flagRow, ui.held));
  return ui;
}

/** Where the learner answers: hold to talk, the box, Send, and what became of the last message. */
function layPanel(who) {
  const ui = {
    error: errorLine(),
    retry: button({ kind: 'secondary', size: 'small', text: common.tryAgain, hidden: true }),
    next: h('p', { class: 'say-next', role: 'status', hidden: true }),
    ready: h('p', { class: 'say-next', role: 'status', hidden: true }),
    asking: h('p', { class: 'say-next', role: 'status' }),
    box: h('textarea', {
      class: 'say-box',
      rows: '1',
      placeholder: sessionWords.placeholder,
      'aria-label': sessionWords.explanation,
      autocomplete: 'off',
    }),
    send: button({ type: 'submit', class: 'send', text: common.send }),
    micLabel: h('span', { class: 'mic-label', text: micWords.hold }),
    log: h('button', { type: 'button', class: 'link', text: sessionWords.earlier }),
    done: button({ kind: 'secondary', size: 'small', class: 'done', text: sessionWords.done }),
    see: button({ text: sessionWords.see }),
    logAgain: h('button', { type: 'button', class: 'link', text: sessionWords.earlier }),
  };
  ui.mic = h(
    'button',
    { class: 'mic', type: 'button', hidden: !canRecord() },
    h('span', { class: 'mic-icon', 'aria-hidden': 'true' }),
    ui.micLabel,
  );
  ui.form = h('form', { class: 'say', 'aria-label': sessionWords.answer(who) }, ui.mic, ui.box, ui.send);
  ui.ending = h('div', { class: 's-ending', hidden: true }, ui.see, ui.logAgain);
  ui.panel = h('div', { class: 's-panel' }, ui.error.el, ui.retry, ui.asking, ui.next, ui.ready, ui.form, ui.ending);
  ui.tools = h('div', { class: 's-tools' }, ui.log, ui.done);
  return ui;
}

/** The whole screen. `code` is the learner's program beside the conversation, or null. A session on the learner's
 *  code is the last of the five steps: the same strip as the code screen. */
export function laySession(who, friend, mark, code) {
  const ui = { ...laySpeech(who), ...layPanel(who) };
  ui.title = h('h1', { class: 's-lesson' });
  ui.count = h('p', { class: 'cap-count', 'aria-live': 'polite' });
  ui.thoughts = h('div', { class: 's-thoughts' }, h('div', { class: 'thought-caption' }, ui.count));
  ui.hint = h('aside', { class: 'hint', hidden: true, 'aria-live': 'polite', 'aria-label': hintWords.other(who) });
  ui.strip = code ? stepsStrip('explain', ['understand', 'plan', 'write', 'trace']) : null;
  ui.section = h(
    'section',
    { class: `session${code ? ' has-code' : ''}` },
    code ? showsMore(h('div', { class: 's-code' }, code.el)) : null,
    h('div', { class: 's-head' }, ui.strip, ui.title),
    ui.thoughts,
    ui.speech,
    ui.hint,
    ui.panel,
    ui.tools,
    h('div', { class: 's-friend' }, friend.el, mark.el),
  );
  return ui;
}
