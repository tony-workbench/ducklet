// The session screen: the friend, the thoughts above their head, one speech bubble, the input and more help.
// When the session is over the same address shows the summary.

import { app, friendName, get, post, speak, transcribe, voice } from './api.js';
import { fromWords, timeSpeech } from './delivery.js';
import { add, daysUntil, h, plural, quoted, richText, tidy } from './dom.js';
import { createFriend } from './friend.js';
import { codeEnd, codePanel, markLines, stepsStrip } from './code.js';
import { beforePlaying, clipsOf, flagButton, hintsBlock, keepTurn, spokenTurn, stopPlaying } from './replay.js';
import { acknowledge, listenAlong, voiceMark } from './reactions.js';
import { chime, endPhrase, roomTone } from './sounds.js';

const PHRASES = { clear: 'got it', vague: 'still fuzzy', wrong: 'doesn\u2019t add up', unseen: 'not heard yet' };
const QUESTIONS = ['why', 'challenge', 'next', 'stuck', 'move_on', 'help', 'own_words'];

const pause = (ms) => new Promise((done) => { setTimeout(done, ms); });
const sayIcon = () => h('span', { class: 'say-icon', 'aria-hidden': 'true' }, h('i'));

/** What the page may call a point. Its name only once it is clear, or when the session is over: many names
 *  hold the very words the learner must find. Before that a vague or wrong point goes by a few of the
 *  learner's own words (`label`, or the start of `quote` when there is no label). This rule holds whatever
 *  the data contains. Returns {name} or {said} or {}. */

/** After a problem: the practice problem of the same kind due now (twins.py), as the next thing to do. When an
 *  answer was shown on the way, the problem counts only once it is done. */
function practiceNext(s) {
  const p = s.code_attempt?.practice;
  if (!p) return null;
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const go = h('button', { type: 'button', class: 'btn', text: `Start ${p.title}`, onclick: async () => {
    go.disabled = true;
    const made = await post('/code', { lesson: p.lesson, friend: app.friend });
    go.disabled = false;
    if (made.ok) location.hash = `code/${made.data.id}`;
    else { error.textContent = made.error; error.hidden = false; }
  } });
  return h('section', { class: 'practice-next' },
    h('h2', { text: 'One more like it, on your own' }),
    h('p', { class: 'note', text: s.code_attempt.owed ? `${s.lesson.title} counts once you solve this one without seeing an answer.`
      : 'The same idea on a new problem. Two more come back in two and seven days.' }),
    go, error);
}

export function called(point, done = false) {
  if (point.name && (point.status === 'clear' || done)) return { name: point.name };
  if (point.status !== 'vague' && point.status !== 'wrong') return {};
  let said = String(point.label || '').trim();
  if (!said) {
    const words = String(point.quote || '').trim().split(/\s+/).filter(Boolean);
    said = words.slice(0, 5).join(' ') + (words.length > 5 ? '\u2026' : '');
  }
  if (said.length > 36) said = `${said.slice(0, 34).replace(/\s+\S*$/, '').replace(/[\s,.;:\u2026]+$/, '')}\u2026`;
  return { said: said ? quoted(said) : 'something you said' };
}

/** A thought bubble for one point: its name and, in words, what the friend makes of it so far.
 *  A button on the session screen (it opens a note), a plain item on the summary. */
export function bubble(point, { button = false, lone = false, done = false } = {}) {
  const label = h('span', { class: 'bubble-name' });
  const words = h('span', { class: 'bubble-words' });
  const steps = h('span', { class: 'steps', 'aria-hidden': 'true' }, [1, 2, 3, 4].map(() => h('i')));
  const state = h('span', { class: 'bubble-state' }, words, steps);
  const el = button
    ? h('button', { type: 'button', class: 'bubble', 'aria-expanded': 'false' }, label, state)
    : h('div', { class: 'bubble', role: 'listitem' }, label, state);
  const update = (p, said = true) => {
    el.dataset.status = p.status;
    el.dataset.hint = String(p.hint || 0);
    const { name, said: own } = called(p, done);
    el.dataset.named = name || own ? '1' : '0';
    // a point not heard yet and not named is a quiet empty dot: no "?" and no words that say nothing
    label.textContent = name || own || (p.status === 'unseen' ? '' : '?');
    label.classList.toggle('said', !name && !!own);
    const phrase = p.status === 'unseen' && (!said || !(name || own)) ? '' : PHRASES[p.status];
    words.textContent = p.status === 'clear' ? `\u2713 ${phrase}` : phrase;
    [...steps.children].forEach((step, i) => step.classList.toggle('used', i < p.hint));
    const hint = p.hint ? `, help ${p.hint} of 4 used` : '';
    el.setAttribute('aria-label', `${name || own || 'A part of the lesson'}: ${PHRASES[p.status]}${hint}`);
  };
  update(point, !lone);
  return { el, update };
}

export async function sessionScreen(view, id, ctx) {
  const loaded = await get(`/sessions/${id || 'none'}`);
  if (!ctx.alive()) return null;
  if (!loaded.ok) {
    add(view, [h('div', { class: 'page narrow' },
      h('h1', { text: 'This session was not found' }),
      h('p', { class: 'lead', text: 'It may have been removed. Pick a problem to start again.' }),
      h('p', {}, h('a', { class: 'btn', href: '#home', text: 'Back to problems' })))]);
    return null;
  }
  if (loaded.data.done) return summary(view, loaded.data, ctx);
  return live(view, loaded.data, ctx);
}

/** A line that quotes a sentence and then ends its own ("… gaps.".) loses the extra full stop, shown and said. */
function tidyLine(data) {
  if (!data?.line?.text) return data;
  const line = { ...data.line, text: tidy(data.line.text) };
  if (typeof line.rest === 'string') line.rest = tidy(line.rest);
  return { ...data, line };
}

function live(view, first, ctx) {
  let s = tidyLine(first);
  let busy = false;
  let act = 0;          // counts what the friend is doing, so a late clip or timer does nothing
  let settleTimer = 0;
  let opening = null;   // the opener being said while the rest of the line is written: { text, turn, done }
  let thinkTimer = 0;   // a long wait for the line: the friend says it is still thinking, once a turn
  let thinking = null;  // that line while it is said, so nothing talks over it
  let waiting = false;  // a sent message whose line has not come in yet
  let thoughtAloud = false;
  let thinkCount = 0;
  let hintHidden = false;
  let openId = null;    // the bubble whose note is open
  let recapOn = false;  // the session is over and the friend has moved on to the recap
  const name = friendName(s.friend);
  const mark = voiceMark();    // beside the friend: it moves with their voice, and shows when they react
  const friend = createFriend(s.friend, { mood: s.line.mood, onVoice: mark.level });
  const nodes = new Map();

  // --- the parts ---------------------------------------------------------------------------------------
  const title = h('h1', { class: 's-lesson' });
  // a session on the learner's code is step 3 of Write, Trace, Explain: the same strip as the code screen
  const head = h('div', { class: 's-head' }, s.code ? stepsStrip('explain', ['understand', 'plan', 'write', 'trace']) : null, title);
  const count = h('p', { class: 'cap-count', 'aria-live': 'polite' });
  const caption = h('div', { class: 'thought-caption' }, count);
  const thoughts = h('div', { class: 's-thoughts' }, caption);
  const trail = h('div', { class: 'trail', 'aria-hidden': 'true' }, h('i'), h('i'), h('i'));
  const asking = h('div', { class: 'asking', 'aria-hidden': 'true', hidden: true });
  const note = h('div', { class: 'note-pop', role: 'dialog', 'aria-label': 'About this point', hidden: true });
  const lineText = h('p', { class: 'speech-text' });
  const heldNote = h('p', { class: 'held-note', hidden: true });
  const flagRow = h('p', { class: 'speech-flag', hidden: true });  // under a line said as help: "Too much"
  const speechBox = h('div', { class: 'speech', 'aria-live': 'polite' },
    lineText, flagRow,
    h('span', { class: 'speech-dots', 'aria-hidden': 'true' }, h('i'), h('i'), h('i')));
  const speech = h('div', { class: 's-speech' }, speechBox, heldNote);

  const hintCard = h('aside', { class: 'hint', hidden: true, 'aria-live': 'polite' });
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const box = h('textarea', {
    class: 'say-box', rows: '1', placeholder: 'Explain it in your own words', 'aria-label': 'Your explanation',
    autocomplete: 'off', oninput: onType, onkeydown: onKey,
  });
  const sendButton = h('button', { class: 'btn', type: 'submit', text: 'Send' });
  const micLabel = h('span', { class: 'mic-label', text: 'Hold to talk' });
  const mic = h('button', { class: 'mic', type: 'button', hidden: !canRecord() },
    h('span', { class: 'mic-icon', 'aria-hidden': 'true' }), micLabel);
  const form = h('form', { class: 'say', onsubmit: (e) => { e.preventDefault(); send(); } }, mic, box, sendButton);

  const earlier = h('button', { type: 'button', class: 'link', text: 'Earlier messages', onclick: openLog });
  const doneWhy = h('span', { class: 'done-why', id: 'done-why', hidden: true });
  const doneButton = h('button', { type: 'button', class: 'btn quiet small done', text: 'I\u2019m done', onclick: finish });
  const tools = h('div', { class: 's-tools' },
    earlier, h('span', { class: 'done-wrap' }, doneWhy, doneButton));
  const ending = h('div', { class: 's-ending', hidden: true },
    h('button', { type: 'button', class: 'btn', text: 'See how it went', onclick: showSummary }),
    h('button', { type: 'button', class: 'link', text: 'Earlier messages', onclick: openLog }));
  const retry = h('button', { type: 'button', class: 'btn quiet small', text: 'Try again', hidden: true, onclick: () => { clearError(); reply(); } });
  const panel = h('div', { class: 's-panel' }, error, retry, form, ending);

  const logList = h('ol', { class: 'log' });
  const drawer = h('dialog', { class: 'drawer', 'aria-label': 'Earlier messages' },
    h('div', { class: 'drawer-head' },
      h('h2', { text: 'Earlier messages' }),
      h('button', { type: 'button', class: 'link', text: 'Close', onclick: () => drawer.close() })),
    logList);
  drawer.addEventListener('click', (e) => { if (e.target === drawer) drawer.close(); });
  drawer.addEventListener('close', () => drawFlag());  // a line flagged in the drawer shows as flagged under the bubble

  // a session about the learner's own program: the code sits beside the conversation, and the lines being
  // talked about light up, from the friend's question and from what the learner says as they say it
  const code = s.code ? codePanel(s.code.lines.join('\n')) : null;
  const codeSide = code ? h('div', { class: 's-code' }, code.el) : null;
  const section = h('section', { class: `session${code ? ' has-code' : ''}` },
    codeSide, head, thoughts, speech, hintCard, panel, tools, h('div', { class: 's-friend' }, friend.el, mark.el),
    trail, asking, drawer);
  view.append(section);

  // --- the code ----------------------------------------------------------------------------------------
  const WORDS = /[A-Za-z_][A-Za-z0-9_]*/g;
  // words of plain English (and Python's own) that say nothing about which line is meant
  const COMMON = new Set('a i an and the is it if in of or to at as be by on so do no not we my me you for while def return else elif with from import this that then'.split(' '));
  const namesIn = (text) => (text.match(WORDS) || []).filter((w) => !COMMON.has(w.toLowerCase()));
  const lineWords = code ? s.code.lines.map((line) => new Set(namesIn(line))) : [];
  let heardLine = 0;
  /** Each part's lines get its colour in the margin; the part being asked about is lit. */
  function drawCode() {
    if (!code) return;
    const rows = [...code.el.children];
    markLines(rows, s.map);  // a line in several parts takes the worst status
    if (heardLine) return;
    const asked = s.map.find((p) => p.id === askedId());
    const said = /\bline (\d+)/i.exec(lineText.textContent || '');
    if (said && rows[Number(said[1]) - 1]) code.light(Number(said[1]), 'lit');
    else if (asked?.lines) lightRange(asked.lines);
    else code.light(0);
  }
  function lightRange([a, b]) {
    code.light(a, 'lit');
    for (let n = a + 1; n <= b; n++) code.el.children[n - 1]?.classList.add('lit');
  }
  /** While the learner types or talks: the line that has the most recent name they used. */
  function followCode(text) {
    if (!code) return;
    const said = /\bline (\d+)/i.exec(text.slice(-40));
    let found = said && code.el.children[Number(said[1]) - 1] ? Number(said[1]) : 0;
    if (!found) {
      const names = namesIn(text).slice(-6).reverse();
      for (const name of names) {
        const i = lineWords.findIndex((set) => set.has(name));
        if (i >= 0) { found = i + 1; break; }
      }
    }
    heardLine = found;
    if (found) code.light(found, 'lit-next');
    else drawCode();
  }

  // --- the map -----------------------------------------------------------------------------------------
  const focusId = () => s.focus || s.map.find((p) => p.status !== 'clear')?.id || null;
  const askedId = () => (!s.done && !s.pending && s.focus && QUESTIONS.includes(s.line.move) ? s.focus : null);

  function drawMap() {
    drawCode();
    const focus = helpNow().point;  // the soft ring: the point more help would be about
    const asked = askedId();
    const firstUnseen = s.map.find((p) => p.status === 'unseen')?.id;
    s.map.forEach((point) => {
      let node = nodes.get(point.id);
      if (!node) {
        node = bubble(point, { button: true });
        node.wrap = h('div', { class: 'thought' }, node.el);
        node.el.addEventListener('click', (e) => { e.stopPropagation(); toggleNote(point.id); });
        nodes.set(point.id, node);
        thoughts.append(node.wrap);
      }
      const before = node.el.dataset.status;
      node.update(point, point.id === firstUnseen);
      node.wrap.classList.toggle('focus', point.id === focus && !s.done);
      node.wrap.classList.toggle('asked', point.id === asked);
      if (before !== point.status) {
        node.el.classList.remove('pop');
        void node.el.offsetWidth;  // start the pop again
        node.el.classList.add('pop');
        if (point.status === 'clear') chime();
      }
    });
    const clear = s.map.filter((p) => p.status === 'clear').length;
    count.textContent = `${name} gets ${clear} of ${plural(s.map.length, 'point')}`;
    title.textContent = [s.lesson.title, s.review ? 'review' : '', s.turn ? `turn ${s.turn} of ${s.max_turns || 12}` : '']
      .filter(Boolean).join(' \u00b7 ');
    if (openId) fillNote();
    layout();
  }

  /** The bubbles sit in a wrapped row in their own panel (app.css). An open note goes into that panel right
   *  under the row of its bubble, so it pushes the rest down and lies over nothing; its tail points at the bubble. */
  function layout() {
    asking.hidden = true;
    const box = nodes.get(openId)?.el;
    if (!box || note.hidden) return;
    const wrap = nodes.get(openId).wrap;
    // the last bubble on the same row as the open one: the note goes after it
    let after = wrap;
    for (let el = wrap.nextElementSibling; el && el !== note; el = el.nextElementSibling) {
      if (el.offsetTop > wrap.offsetTop + 4) break;
      after = el;
    }
    if (after.nextElementSibling !== note) after.after(note);
    const panel = thoughts.getBoundingClientRect();
    const spot = box.getBoundingClientRect();
    const x = Math.round((spot.left + spot.right) / 2 - panel.left - 14);
    note.style.setProperty('--tail', `${Math.max(12, x)}px`);
  }

  // --- the note on a bubble: what the friend makes of it and what to do; the bubble already shows the words
  function fillNote() {
    const point = s.map.find((p) => p.id === openId);
    if (!point) return closeNote();
    const advice = {
      clear: 'Explained in your own words.',
      vague: `Tell ${name} why, or give an example.`,
      wrong: point.id === askedId() ? `${name}\u2019s question is about this one. Think it through again.` : 'Think this one through again.',
      unseen: 'You have not brought this up yet.',
    }[point.status];
    note.dataset.status = point.status;
    note.replaceChildren(
      h('p', { class: 'note-state', text: PHRASES[point.status].replace(/^./, (c) => c.toUpperCase()) }),
      h('p', { class: 'note-advice', text: advice }));
  }

  function toggleNote(id) {
    if (openId === id) return closeNote();
    closeNote();
    openId = id;
    nodes.get(id).el.setAttribute('aria-expanded', 'true');
    thoughts.append(note);
    note.hidden = false;
    fillNote();
    layout();
  }

  function closeNote() {
    if (openId) nodes.get(openId)?.el.setAttribute('aria-expanded', 'false');
    openId = null;
    note.hidden = true;
    note.remove();
  }

  const onDocKey = (e) => {
    if (e.key === 'Escape' && openId) {
      const el = nodes.get(openId)?.el;
      closeNote();
      el?.focus();
    }
  };
  const onDocClick = (e) => { if (openId && !note.contains(e.target)) closeNote(); };
  document.addEventListener('keydown', onDocKey);
  document.addEventListener('click', onDocClick);

  // --- the friend's line -------------------------------------------------------------------------------
  function drawLine() {
    const text = shownText();
    if (lineText.textContent !== text) {
      lineText.textContent = text;
      heardLine = 0;
      drawCode();
      lineText.classList.toggle('long', text.length > 150);
      lineText.classList.remove('fresh');
      void lineText.offsetWidth;
      lineText.classList.add('fresh');
    }
    const held = s.held || [];
    heldNote.hidden = !held.length;
    heldNote.textContent = held.length ? `${name} held back a spoiler` : '';
    heldNote.title = held.length ? held[0].reason : '';
    drawFlag();
  }

  /** A line said as help can be flagged where it stands. It is the last entry of the log. */
  function drawFlag() {
    const last = s.log.length - 1;
    const shows = !s.done && s.line.move === 'help' && s.log[last]?.who === 'friend';
    flagRow.hidden = !shows;
    flagRow.replaceChildren(shows ? flagButton(s, last, { words: true }) : '');
  }

  /** The words in the friend's bubble: the line, and at the end the recap. */
  function shownText() {
    return recapOn && s.recap ? s.recap : s.line.text;
  }

  /** The session is over: the friend's last line, then the recap in its place, one voice after the other. */
  async function performEnd() {
    const my = ++act;
    clearTimeout(settleTimer);
    friend.idle(false);
    friend.setMood(s.line.mood);
    const voiced = speak(s.line.text, s.friend, s.line.mood)
      .then((blob) => (blob && my === act && section.isConnected ? friend.say(blob, s.line.mood) : pause(2600)));
    if (s.line.clip) await friend.play(s.line.clip);
    await voiced;
    if (my !== act || !section.isConnected) return;
    recapOn = true;
    drawLine();
    layout();
    const blob = await speak(s.recap, s.friend, s.line.mood);
    if (blob && my === act && section.isConnected) await friend.say(blob, s.line.mood);
    if (my !== act || !section.isConnected) return;
    endPhrase();
    settleTimer = setTimeout(rest, 3200, my);
  }

  /** Acts out the line that has just come in, whichever kind it is. */
  const actOut = () => (s.done && s.recap ? performEnd() : perform());

  /** The opener ("Oh, got it.") of a line still being written, said as soon as the judgement is in. Its
   *  promise ends when it has been said; `perform` then says only the rest. */
  function sayOpener(text) {
    const turn = s.turn;
    clearTimeout(thinkTimer);
    const clip = voice(text, s.friend, 'gotit');
    const done = Promise.all([clip, thinking]).then(([blob]) => (blob && section.isConnected && s.turn === turn ? friend.say(blob, 'gotit') : null))
      .then(() => thinkLater(THINK_AFTER_MS));
    opening = { text, turn, done };
  }

  /** When the friend has said nothing for THINK_AFTER_MS while the line is still being written, it says it is
   *  thinking ("Hmm, let me think."), at most once a turn. Fixed words: nothing about the lesson. */
  function thinkLater(ms) {
    clearTimeout(thinkTimer);
    if (!waiting || thoughtAloud) return;
    thinkTimer = setTimeout(() => {
      if (!waiting || thoughtAloud || !section.isConnected) return;
      thoughtAloud = true;
      const text = THINK_ALOUD[thinkCount++ % THINK_ALOUD.length];
      thinking = voice(text, s.friend, 'thinking').then((blob) => (blob && waiting && section.isConnected ? friend.say(blob, 'thinking') : null));
    }, ms);
  }

  function lineIn() {
    waiting = false;
    clearTimeout(thinkTimer);
  }

  /** Says a line one sentence at a time, the next one asked for while the one before is being said, so the
   *  first words come as soon as the first sentence is voiced. */
  async function sayLine(my, text, mood) {
    const parts = sentences(text);
    let next = parts.length ? voice(parts[0], s.friend, mood) : null;
    for (let i = 0; i < parts.length; i += 1) {
      const blob = await next;
      if (my !== act || !section.isConnected) return;
      next = i + 1 < parts.length ? voice(parts[i + 1], s.friend, mood) : null;
      if (blob) await friend.say(blob, mood);
      if (my !== act || !section.isConnected) return;
    }
  }

  /** Acts out a new line: the hold-back clip if a draft was refused, the voice, the clip, then back to listening. */
  async function perform() {
    const my = ++act;
    clearTimeout(settleTimer);
    friend.idle(false);
    const held = (s.held || []).length > 0;
    friend.setMood(held ? 'holdback' : s.line.mood);
    if (held) {
      await friend.play('holdback');
      if (my !== act) return;
      friend.setMood(s.line.mood);
    }
    // the opener said early is not said again; the model's own "got it" after it is left out too (session.py)
    const early = opening && opening.turn === s.turn && s.line.opener === opening.text ? opening : null;
    opening = null;
    const after = early ? s.line.rest ?? s.line.text.slice(early.text.length) : s.line.text;
    Promise.all([early ? early.done : null, thinking]).then(() => (my === act ? sayLine(my, after, s.line.mood) : null));
    thinking = null;
    if (s.line.clip && !(held && s.line.clip === 'holdback') && !early) await friend.play(s.line.clip);
    if (my !== act) return;
    settleTimer = setTimeout(rest, 3200, my);
  }

  function rest(my = act) {
    if (my !== act || busy) return;
    friend.setMood('listening');
    friend.idle(true);
  }

  function think() {
    act += 1;
    clearTimeout(settleTimer);
    friend.idle(false);
    friend.stop();
    friend.quiet();
    friend.setMood('thinking');
  }

  // --- hints -------------------------------------------------------------------------------------------
  /** The point more help would be about, and how much help it has had. The server says so in `help`; data
   *  without that field uses the point the friend is asking about. */
  function helpNow() {
    if (s.help) return { point: s.help.point || null, level: s.help.level || 0 };
    const point = focusId();
    return { point, level: s.map.find((p) => p.id === point)?.hint || 0 };
  }

  /** What the friend holds up when they step in: the part of the code or handout, the sentence with gaps (when
   *  no model taught it on another example), the notes. A nudge or a taught example is the friend's line. */
  function drawHint() {
    const hint = s.hint;
    const shows = !!hint && hint.kind !== 'direction' && !!hint.text;
    hintCard.replaceChildren();
    hintCard.hidden = !shows || hintHidden;
    if (!shows) return;
    hintCard.dataset.kind = hint.kind;
    const title = { section: `${name} shows you this part`, blanks: `${name} shows you a sentence with gaps`, told: `${name} reads you their notes` }[hint.kind];
    hintCard.append(h('div', { class: 'hint-head' },
      h('span', { class: 'hint-title', text: title || `${name} shows you this` }),
      h('button', { type: 'button', class: 'link hint-close', text: 'Put away', onclick: () => { hintHidden = true; drawHint(); layout(); } })));
    if (hint.kind === 'section') {
      if (hint.heading) hintCard.append(h('h3', { class: 'hint-heading', text: hint.heading }));
      hintCard.append(h('div', { class: 'hint-text long' }, richText(hint.text)));
    } else if (hint.kind === 'blanks') {
      const parts = String(hint.text).split(/_{2,}/);
      hintCard.append(h('p', { class: 'hint-text' },
        parts.map((part, i) => [part, i < parts.length - 1 ? h('span', { class: 'blank', 'aria-label': 'gap' }) : null])));
    } else {
      hintCard.append(h('p', { class: 'hint-text', text: hint.text }));
      if (hint.kind === 'told') {
        hintCard.append(h('p', { class: 'hint-note', text: 'Now say it your way.' }));
      }
    }
  }

  // --- saying something --------------------------------------------------------------------------------
  function setBusy(on) {
    busy = on;
    section.classList.toggle('busy', on);
    sendButton.disabled = on;
    doneButton.disabled = on;
    mic.disabled = on;
  }

  /** A failed request in a few words: no answer at all, or the server's own reason. */
  const problem = (r) => (r.status === 0 || r.status >= 500 ? 'No answer. Try again.' : r.error);

  function fail(message) {
    act += 1;
    error.textContent = message;
    error.hidden = false;
    friend.setMood('sorry');
    settleTimer = setTimeout(rest, 5000, act);
  }

  function clearError() {
    error.hidden = true;
    error.textContent = '';
  }

  function grow() {
    box.style.setProperty('height', 'auto');
    box.style.setProperty('height', `${Math.min(168, box.scrollHeight + 2)}px`);
  }

  function onType() {
    grow();
    if (!box.value.trim()) spoken = [];  // what was said was deleted: the next message starts from nothing
    if (!error.hidden) clearError();
    followCode(box.value);
  }

  function onKey(e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  }

  async function send() {
    const text = box.value.trim().slice(0, MAX_MESSAGE);
    if (busy || s.done) return;
    if (!text) return box.focus();
    if (!spoken.length) clips = [];
    clearError();
    setBusy(true);
    think();
    // two steps: the judgement comes first and fills in the thoughts, the friend's line follows
    // a message said out loud carries its timings (delivery.js): numbers, never the recording
    acknowledge(s.friend, () => busy);
    waiting = true;
    thoughtAloud = false;
    thinking = null;
    thinkLater(THINK_BEFORE_JUDGED_MS);  // the opener usually comes first: only a slow judgement gets the words
    const r = await post(`/sessions/${s.id}/say`, { text, two_step: true, ...(spoken.length ? { spoken } : {}) });
    if (!section.isConnected) return;
    if (!r.ok) {
      lineIn();
      setBusy(false);
      return fail(problem(r));
    }
    if (r.data.again) {  // the message could not be judged: the friend asks for it again, the words stay in the box
      s = tidyLine(r.data);
      return showReply();
    }
    keepTurn(s.id, r.data.turn, clips);  // the recordings stay in this page's memory, for the summary (replay.js)
    spoken = [];
    clips = [];
    box.value = '';
    grow();
    hintHidden = false;
    closeNote();
    s = tidyLine(r.data);
    if (!s.pending) return showReply();
    if (s.opener) sayOpener(s.opener);  // the judgement is in: "got it" now, the rest when written
    else thinkLater(THINK_NO_OPENER_MS);  // no opener to say: the line is seconds away, so the friend says it is thinking
    draw();  // the map only: the line is still the old one, and the friend is still thinking
    reply();
  }

  /** Fetches the friend's line for a judged turn. Input and help stay off until it is in. */
  async function reply() {
    retry.hidden = true;
    setBusy(true);
    speechBox.classList.add('waiting');
    if (!opening) friend.setMood('thinking');
    const r = await post(`/sessions/${s.id}/reply`);
    if (!section.isConnected) return;
    if (!r.ok) {
      lineIn();
      fail(problem(r).replace(' Try again.', ''));  // the button under it says the rest
      retry.hidden = false;
      return;
    }
    s = tidyLine(r.data);
    showReply();
  }

  function showReply() {
    lineIn();
    speechBox.classList.remove('waiting');
    setBusy(false);
    draw();
    actOut();
    if (!s.done) box.focus({ preventScroll: true });
  }

  async function finish() {
    if (busy) return;
    clearError();
    setBusy(true);
    const r = await post(`/sessions/${s.id}/finish`);
    if (!section.isConnected) return;
    setBusy(false);
    if (!r.ok) return fail(problem(r));
    closeNote();
    s = tidyLine(r.data);
    draw();
    actOut();  // the friend's last line and the recap; the button under them opens the summary
  }

  function showSummary() {
    const data = s;
    cleanup();
    view.replaceChildren();
    cleanup = summary(view, data, ctx);
  }

  // --- hold to talk ------------------------------------------------------------------------------------
  function canRecord() {
    return app.canTalk && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined';
  }

  let holding = false;
  let recorder = null;
  let stream = null;
  let timer = null;   // times the speech and the pauses of the hold in progress
  let spoken = [];    // the timings and words of each hold whose words are in the box
  let clips = [];     // the recording of each of those holds, with its words and their times if the service gave them

  // while the button is held the friend reacts to a pause: a nod, the mark, and a tiny sound when there is a voice
  const along = listenAlong(s.friend, () => {
    if (!friend.react()) return false;
    mark.heard();
    return true;
  });

  const dropStream = () => { stream?.getTracks().forEach((track) => track.stop()); stream = null; };

  async function micDown(e) {
    if (e.type === 'keydown' && (e.key !== ' ' || e.repeat)) return;
    e.preventDefault();
    if (holding || busy || recorder) return;
    holding = true;
    clearError();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      holding = false;
      return fail('Mic blocked. Type instead.');
    }
    if (!holding) return dropStream();  // let go before the microphone was ready
    const chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.addEventListener('dataavailable', (ev) => { if (ev.data.size) chunks.push(ev.data); });
    recorder.addEventListener('stop', () => heard(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }), timer?.stop()));
    recorder.start();
    along.start();
    timer = timeSpeech(stream, along.level);
    mic.classList.add('recording');
    micLabel.textContent = 'Listening';
    friend.setMood('listening');
  }

  function micUp(e) {
    if (e.type === 'keyup' && e.key !== ' ') return;
    holding = false;
    if (recorder?.state === 'recording') recorder.stop();
  }

  async function heard(blob, timing) {
    along.stop();
    recorder = null;
    timer = null;
    dropStream();
    mic.classList.remove('recording');
    micLabel.textContent = 'Hold to talk';
    if (blob.size < 1200 || !section.isConnected) return;
    mic.classList.add('working');
    micLabel.textContent = 'Writing it down';
    const r = await transcribe(blob, s.id);
    mic.classList.remove('working');
    micLabel.textContent = 'Hold to talk';
    if (!section.isConnected) return;
    if (r.status === 409) {
      app.canTalk = false;
      mic.hidden = true;
    }
    if (!r.ok) return fail(problem(r));
    const text = String(r.data.text || '').trim();
    if (!text) return fail('Nothing heard. Try again.');
    if (!box.value.trim()) {
      spoken = [];
      clips = [];
    }
    const timed = fromWords(r.data.words) || timing;  // word times from the speech service, else the microphone's
    if (timed?.speaking_ms) {
      spoken.push({ ...timed, transcript: text });
      clips.push({ blob, text, words: r.data.words || null });
    }
    box.value = box.value.trim() ? `${box.value.trimEnd()} ${text}` : text;
    grow();
    followCode(box.value);
    box.focus();
  }

  mic.addEventListener('pointerdown', micDown);
  mic.addEventListener('pointerup', micUp);
  mic.addEventListener('pointerleave', micUp);
  mic.addEventListener('pointercancel', micUp);
  mic.addEventListener('keydown', micDown);
  mic.addEventListener('keyup', micUp);
  mic.addEventListener('contextmenu', (e) => e.preventDefault());

  // --- earlier lines -----------------------------------------------------------------------------------
  function openLog() {
    logList.replaceChildren(...s.log.map((entry, i) => {
      if (entry.who === 'hint') return h('li', { class: 'log-hint', text: `${name} stepped in with more help (${entry.level} of 4).` });
      return h('li', { class: `log-${entry.who === 'you' ? 'you' : 'friend'}` },
        h('span', { class: 'log-who', text: entry.who === 'you' ? 'You' : name },
          entry.who === 'you' || !entry.turn ? null : flagButton(s, i)),
        entry.who === 'you' ? richText(entry.text, 'log-own') : h('p', { text: entry.text }));
    }));
    drawer.showModal();
    logList.scrollTop = logList.scrollHeight;
  }

  // --- drawing -----------------------------------------------------------------------------------------
  function draw() {
    earlier.hidden = (s.log || []).length < 2;  // only the line on screen so far: nothing earlier to open
    drawLine();
    drawHint();
    form.hidden = s.done;
    tools.hidden = s.done;
    roomTone(!s.done);
    if (s.done && !s.recap && !section.classList.contains('over')) endPhrase();
    section.classList.toggle('over', s.done);
    ending.hidden = !s.done;
    drawMap();
  }

  let boxWidth = 0;
  const watcher = new ResizeObserver(() => {
    if (box.clientWidth !== boxWidth) {  // a new width wraps the text again: fit the box to it
      boxWidth = box.clientWidth;
      grow();
    }
    layout();
  });
  for (const part of [section, thoughts, speechBox, panel, hintCard].filter(Boolean)) watcher.observe(part);
  let cleanup = () => {
    act += 1;
    clearTimeout(settleTimer);
    watcher.disconnect();
    document.removeEventListener('keydown', onDocKey);
    document.removeEventListener('click', onDocClick);
    timer?.stop();
    along.stop();
    roomTone(false);
    dropStream();
    friend.destroy();
  };

  draw();
  friend.warm(['ask', 'puzzled', 'gotit', 'holdback', 'talk-curious', 'thinking', 'thinking2']);
  if (s.pending) {  // reloaded in the middle of a turn
    think();
    reply();
  } else if (app.started.delete(s.id)) actOut();
  else rest();
  if (matchMedia('(min-width: 900px)').matches) box.focus({ preventScroll: true });
  return () => cleanup();
}

// --- summary ---------------------------------------------------------------------------------------------

/** What the friend says when the line is slow to come (session.js thinkLater). The same words are made
 *  ahead in the friend's voice when a session starts (session.py THINK_ALOUD). */
export const THINK_ALOUD = ['Hmm, let me think.', 'Hold on, let me think about that.', 'Mm, give me a second.'];
export const THINK_AFTER_MS = 2500;        // silence after the opener before the friend says it is thinking
export const THINK_BEFORE_JUDGED_MS = 5000; // a judgement this slow gets the words before it is in
export const THINK_NO_OPENER_MS = 600;      // judged, no opener: a beat, then the words
const MAX_MESSAGE = 4000;  // what the server reads of a message (session.hear); a longer paste is cut, never refused

/** A line cut into sentences to be voiced one by one. A piece too short to sound natural on its own
 *  ("Oh." "Wait,") stays with the next one. A pure function. */
export function sentences(text, shortest = /[\u4e00-\u9fff]/.test(text || '') ? 6 : 16) {
  // cut after an end mark (and a closing quote or bracket): at the space after it, or right after a Chinese one
  const pieces = String(text || '').trim().split(/(?<=[.?!。？！]+["'”’)]*)\s+|(?<=[。？！]+["'”’)]*)(?=\S)/).filter(Boolean);
  const out = [];
  let carry = '';
  for (const piece of pieces) {
    carry = carry ? `${carry}${/[\u4e00-\u9fff]$/.test(carry) ? '' : ' '}${piece}` : piece;
    if (carry.trim().length >= shortest) {
      out.push(carry.trim());
      carry = '';
    }
  }
  if (carry.trim()) {
    if (out.length && carry.trim().length < shortest) out[out.length - 1] += `${/[\u4e00-\u9fff]$/.test(out[out.length - 1]) ? '' : ' '}${carry.trim()}`;
    else out.push(carry.trim());
  }
  return out;
}

/** A part's status in two or three words. */
function statusTag(point) {
  if (point.status === 'clear') return point.on_your_own ? 'Got it' : point.told ? 'Told, then got it' : 'Got it, with help';
  return { vague: 'Still fuzzy', wrong: 'Doesn’t add up', unseen: 'Not heard yet' }[point.status];
}

const CODE_HEADINGS = new Set(['Your code', 'The problem']);  // in a code lesson the lines say more
const RANK = { wrong: 0, vague: 1, unseen: 2, clear: 3 };

/** Where to look and how much help it took, in a few words. */
function partMeta(point) {
  const meta = [];
  if (point.lines) meta.push(point.lines[0] === point.lines[1] ? `line ${point.lines[0]}` : `lines ${point.lines[0]}–${point.lines[1]}`);
  else if (point.section && !CODE_HEADINGS.has(point.section)) meta.push(`re-read ${quoted(point.section)}`);
  if (!point.told && point.hint) meta.push(`hint ${point.hint} of 4`);
  return meta.join(' · ');
}

/** A spoken turn drawn as a strip: speech as solid stretches, each pause of 300 ms or more as a gap, in
 *  proportion. It draws itself from left to right, so a turn with long pauses visibly stalls. */
function speechStrip(row) {
  const total = Number(row.speaking_ms) || 0;
  if (!total) return null;
  const pauses = (row.pauses || []).filter((p) => p.length_ms > 0 && p.start_ms >= 0 && p.start_ms < total);
  const parts = [];
  let at = 0;
  for (const p of pauses) {
    if (p.start_ms > at) parts.push(['speech', p.start_ms - at]);
    parts.push(['pause', Math.min(p.length_ms, total - p.start_ms)]);
    at = p.start_ms + p.length_ms;
  }
  if (at < total) parts.push(['speech', total - at]);
  const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;
  return h('span', { class: 'said-strip', 'aria-hidden': 'true', style: `--secs:${Math.min(8, Math.max(2, total / 1000))}` },
    h('span', { class: 'said-track' }, parts.map(([kind, ms]) => h('i', { class: kind, style: `flex-grow:${ms}` },
      kind === 'pause' && ms >= 1500 ? h('b', { text: seconds(ms) }) : null))),
    h('span', { class: 'said-length', text: seconds(total) }));
}

/** The summary's one list of the parts: each with its status and the learner's own words, said once. Parts
 *  explained in the same turn, or with the same words, share a row. A turn said out loud shows as its
 *  sentences with how it came out (a strip of speech and pauses) and, while this page still holds the
 *  recording, a play button; a typed part shows the words that were judged. */
function partsBlock(s) {
  const m = s.mastery;
  const turns = new Map((m.turns || []).map((row) => [row.turn, row]));
  const delivered = new Map((m.delivery || []).map((row) => [row.id, row]));
  const mine = s.log.filter((entry) => entry.who === 'you' && entry.text);
  const rows = new Map();
  let anyClip = false;
  let anySpoken = false;
  for (const p of m.points) {
    const words = p.status === 'wrong' && p.claim ? p.claim : p.quote;
    let entry = null;
    const said = delivered.get(p.id);
    if (said) entry = mine.find((e) => e.turn === said.turn) || null;
    if (!entry && p.quote) {
      const found = [...mine].reverse().find((e) => e.text.includes(p.quote));
      if (found && turns.has(found.turn)) entry = found;
    }
    const key = entry ? `turn:${entry.turn}` : words ? `words:${words}` : `part:${p.id}`;
    if (!rows.has(key)) rows.set(key, { parts: [], entry, words, claim: !entry && p.status === 'wrong' && !!p.claim });
    rows.get(key).parts.push(p);
  }
  const sorted = [...rows.values()].map((row) => ({ ...row, rank: Math.min(...row.parts.map((p) => RANK[p.status])) }))
    .sort((a, b) => a.rank - b.rank);
  const list = h('ol', { class: 'parts' }, sorted.map((row, n) => {
    const turn = row.entry ? turns.get(row.entry.turn) : null;
    const clips = row.entry ? clipsOf(s.id, row.entry.turn) : [];
    const spoken = turn ? spokenTurn(row.entry, turn, clips, speechStrip) : null;
    anyClip ||= clips.length > 0 && !!turn;
    anySpoken ||= !!turn;
    const status = row.parts.reduce((w, p) => (RANK[p.status] < RANK[w] ? p.status : w), 'clear');
    const verdict = turn ? (turn.verdict === 'hesitant' ? `Hesitant · ${turn.reason}` : 'Fluent') : '';
    let words = null;
    if (spoken) words = spoken.words;
    else if (row.words && row.claim) words = h('p', { class: 'point-claim' }, h('span', { class: 'point-label', text: 'You said ' }), quoted(row.words));
    else if (row.words) words = h('blockquote', { class: 'point-quote', text: quoted(row.words) });
    return h('li', { class: spoken ? 'part spoken' : 'part', data: { status, verdict: turn ? turn.verdict : 'typed' }, style: `--n:${n}` },
      h('div', { class: 'part-head' },
        spoken?.button || null,
        h('ul', { class: 'part-names' }, row.parts.map((p) => h('li', {},
          h('h3', { class: 'part-name', text: p.name }),
          h('span', { class: 'tag', data: { status: p.status }, text: statusTag(p) }),
          partMeta(p) ? h('span', { class: 'point-meta', text: partMeta(p) }) : null)))),
      turn ? h('div', { class: 'part-said', data: { verdict: turn.verdict } }, spoken.strip, h('span', { class: 'part-verdict', text: verdict })) : null,
      words);
  }));
  return h('section', { class: 'parts-block' },
    h('h2', { text: 'Each part' }),
    list,
    anySpoken && !anyClip ? h('p', { class: 'said-note', text: 'Recording gone' }) : null);
}

function summary(view, s, ctx) {
  const m = s.mastery;
  const friend = createFriend(s.friend, { mood: m.on_your_own === m.total ? 'gotit' : 'listening' });

  // out loud, in the friend's voice: the recap, and a card's question (never its answer)
  let saying = 0;
  beforePlaying(() => {  // the learner's own recording takes the place of the friend's voice
    saying += 1;
    friend.quiet();
    for (const other of view.querySelectorAll('.say-it.on')) other.classList.remove('on');
  });
  async function aloud(text, button) {
    const my = ++saying;
    stopPlaying();
    friend.quiet();
    for (const other of view.querySelectorAll('.say-it.on')) other.classList.remove('on');
    button.classList.add('on');
    const blob = await speak(text, s.friend);
    if (blob && my === saying && button.isConnected) await friend.say(blob);
    if (my === saying) button.classList.remove('on');
  }
  const canSay = app.voice && app.canTalk;
  const recapLine = h('p', { class: 'recap-line', hidden: true, text: s.recap || '' });
  const recapBlock = s.recap ? h('div', { class: 'recap' },
    h('button', { type: 'button', class: 'say-it', onclick: (e) => { recapLine.hidden = false; aloud(s.recap, e.currentTarget); } },
      sayIcon(), 'Recap'),
    recapLine) : null;
  const sayCard = (card) => (canSay ? h('button', {
    type: 'button', class: 'say-it', 'aria-label': 'Read the question', title: 'Read the question',
    onclick: (e) => aloud(card.front, e.currentTarget),
  }, sayIcon()) : null);

  let cards = s.cards || [];
  const cardsBlock = h('section', { class: 'made' });
  const reviewLink = h('a', { class: 'btn quiet', href: '#cards', text: 'Review cards' });
  const declineError = h('p', { class: 'error', role: 'alert', hidden: true });
  const partName = (card) => card.name || m.points.find((p) => card.id?.endsWith(`#${p.id}`))?.name || '';

  /** A card for a part that was explained, only hesitantly, is an offer: this takes it back. */
  async function decline(card, button) {
    button.disabled = true;
    const r = await post('/cards/decline', { id: card.id });
    if (!cardsBlock.isConnected) return;
    declineError.hidden = r.ok;
    declineError.textContent = r.ok ? '' : r.error;
    if (!r.ok) {
      button.disabled = false;
      return;
    }
    cards = cards.filter((c) => c.id !== card.id);
    drawCards();
  }

  /** A card without a question of its own asks to explain its part: the part's name is already above it. */
  const frontOf = (card) => (card.front === `Explain: ${partName(card)}` ? 'Explain it in your own words' : tidy(card.front));

  function drawCards() {
    reviewLink.hidden = !cards.length;
    if (!cards.length) {
      cardsBlock.replaceChildren(h('p', { class: 'lead', text: 'No cards this time.' }));
      return;
    }
    const days = Math.min(...cards.map((c) => daysUntil(c.due)));
    cardsBlock.replaceChildren(
      h('div', { class: 'made-head' },
        h('h2', { text: `${plural(cards.length, 'card')} made` }),
        h('span', { class: 'made-when', text: `back in ${plural(days, 'day')}` })),
      h('ul', { class: 'made-list' }, cards.map((c, n) => {
        const top = h('div', { class: 'made-top' }, h('span', { class: 'made-name', text: partName(c) }), sayCard(c));
        if (!c.hesitant) return h('li', { style: `--n:${n}` }, top, h('p', { class: 'made-front', text: frontOf(c) }));
        const button = h('button', { type: 'button', class: 'link', text: 'Remove card', onclick: () => decline(c, button) });
        return h('li', { class: 'offered', style: `--n:${n}` }, top, h('p', { class: 'made-front', text: frontOf(c) }),
          h('span', { class: 'made-why' }, h('span', { text: 'Hesitant' }), button));
      })),
      declineError);
  }
  drawCards();

  const end = codeEnd(s);
  view.append(h('div', { class: 'duo page summary' },
    h('header', { class: 'duo-head' },
      h('p', { class: 'kicker', text: s.review ? `${s.lesson.title} · review` : s.lesson.title }),
      h('h1', { text: `${m.on_your_own} of ${m.total} explained on your own` }),
      end.top,
      recapBlock),
    h('div', { class: 'duo-friend' }, friend.el),
    h('div', { class: 'duo-body' },
      end.body,
      partsBlock(s),
      hintsBlock(s),
      cardsBlock,
      practiceNext(s),
      h('p', { class: 'actions' },
        h('a', { class: `btn${s.code_attempt?.practice ? ' quiet' : ''}`, href: '#home', text: 'Back to problems' }),
        reviewLink))));
  if (s.code_attempt && m.on_your_own === m.total) friend.play('cheer');  // every part explained on their own
  window.scrollTo(0, 0);
  return () => {
    stopPlaying();
    friend.destroy();
  };
}
