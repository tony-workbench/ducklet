// The session screen while the learner explains: the friend, the thoughts above their head, one speech bubble,
// the input and more help.
//
// `live` is the screen's one state object, shared by its parts:
//   s        the session as the server knows it          running  a request of this session is on its way
//   act      counts what the friend is doing             opener   the first words of a line still being written
//   recapOn  the friend has moved on to the recap        hintAway the learner put the friend's card away
// Its parts: ui (session-parts.js), code, map, lines (session-voice.js), talk, mic, log.

import { app, friendName, post } from './api.js';
import { autoGrow, onResize, setText, showsMore, tidy } from './dom.js';
import { createFriend } from './friend.js';
import { voiceMark } from './reactions.js';
import { flagButton } from './flags.js';
import { createCodeSide } from './session-code.js';
import { drawHint } from './session-hint.js';
import { keepInSight } from './sight.js';
import { showCurrent } from './steps.js';
import { createLog } from './session-log.js';
import { PointMap } from './session-map.js';
import { Mic } from './session-mic.js';
import { laySession } from './session-parts.js';
import { Talk } from './session-talk.js';
import { Lines } from './session-voice.js';
import { endPhrase, roomTone } from './sounds.js';
import { session as words } from './strings-session.js';

const QUESTIONS = new Set(['why', 'challenge', 'next', 'stuck', 'move_on', 'help', 'own_words']);
const LONG_LINE = 150; // characters: a longer line is set smaller
const FIRST_CLIPS = ['ask', 'puzzled', 'gotit', 'holdback', 'talk-curious', 'thinking', 'thinking2'];

/** A line that quotes a sentence and then ends its own ("… gaps.".) loses the extra full stop, shown and said. */
function tidyLine(data) {
  if (!data?.line?.text) return data;
  const line = { ...data.line, text: tidy(data.line.text) };
  if (typeof line.rest === 'string') line.rest = tidy(line.rest);
  return { ...data, line };
}

/** What the page works out from the session. */
function readings(live) {
  /** The point the friend is asking about, or null. */
  live.asked = () => {
    const { s } = live;
    return !s.done && !s.pending && s.focus && QUESTIONS.has(s.line.move) ? s.focus : null;
  };
  /** The point more help would be about, and how much help it has had. */
  live.help = () => {
    const { s } = live;
    if (s.help) return { point: s.help.point || null, level: s.help.level || 0 };
    const point = s.focus || s.map.find((p) => p.status !== 'clear')?.id || null;
    return { point, level: s.map.find((p) => p.id === point)?.hint || 0 };
  };
  live.set = (data) => {
    live.s = tidyLine(data);
  };
  /** The words in the friend's bubble: the first words of a line still being written, the line, then the recap. */
  live.words = () => {
    const { s } = live;
    if (live.recapOn && s.recap) return s.recap;
    return live.opener && s.pending ? live.opener : s.line.text;
  };
  /** With the local trace on, the server hears how long the learner waited for the line. */
  live.onScreen = () => {
    if (!app.trace || !live.sentAt) return;
    const ms = Math.round(performance.now() - live.sentAt);
    live.sentAt = 0;
    requestAnimationFrame(() => post(`/sessions/${live.s.id}/seen`, { turn: live.s.turn, ms }));
  };
}

function drawLine(live) {
  const { s, ui } = live;
  const text = live.words();
  ui.bubble.classList.toggle('opened', !!(live.opener && s.pending));
  if (ui.lineText.textContent !== text) {
    setText(ui.lineText, text);
    ui.lineText.classList.toggle('long', text.length > LONG_LINE);
    ui.lineText.classList.remove('fresh');
    void ui.lineText.offsetWidth; // start its fade again
    ui.lineText.classList.add('fresh');
    live.code?.newLine();
    live.newLine = true;
  }
  ui.held.hidden = !s.held?.length;
  ui.held.textContent = s.held?.length ? words.heldBack(live.who) : '';
}

/** A line said as help can be flagged where it stands. It is the last entry of the log. */
function drawFlag(live) {
  const { s, ui } = live;
  const last = s.log.length - 1;
  const shows = !s.done && s.line.move === 'help' && s.log[last]?.who === 'friend';
  ui.flagRow.hidden = !shows;
  ui.flagRow.replaceChildren(shows ? flagButton(s, last, { worded: true }) : '');
}

function draw(live) {
  const { s, ui } = live;
  ui.log.hidden = (s.log || []).length < 2; // only the line on screen so far: nothing earlier to open
  drawLine(live);
  drawFlag(live);
  drawHint(ui.hint, s.hint, live.who, live.hintAway, () => {
    live.hintAway = true;
    draw(live);
  });
  ui.form.hidden = s.done;
  ui.tools.hidden = s.done;
  roomTone(!s.done);
  if (s.done && !s.recap && !ui.section.classList.contains('over')) endPhrase();
  ui.section.classList.toggle('over', !!s.done);
  ui.ending.hidden = !s.done;
  const about = [s.lesson.title, s.review ? words.review : '', s.turn ? words.turn(s.turn, s.max_turns || 12) : ''];
  ui.title.textContent = about.filter(Boolean).join(' · ');
  live.code?.draw();
  live.map.draw();
  // a new line is never left behind the answer at the foot
  if (live.newLine) live.sight.show();
  live.newLine = false;
}

/** The box grows with its text and lights the code it is about. */
function listenToBox(live) {
  const { ui } = live;
  live.grow = autoGrow(ui.box);
  ui.box.addEventListener('input', () => {
    if (!ui.box.value.trim()) live.mic.clear(); // what was said was deleted: the next message starts from nothing
    if (!ui.error.el.hidden && ui.retry.hidden) live.talk.clearError();
    live.code?.follow(ui.box.value);
  });
  ui.box.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    live.talk.send();
  });
  ui.form.addEventListener('submit', (e) => {
    e.preventDefault();
    live.talk.send();
  });
}

/** A new width wraps the text again: the box and the open note are fitted to it. */
function watchSizes(live) {
  const { ui } = live;
  let width = 0;
  const watcher = onResize(() => {
    if (ui.box.clientWidth !== width) {
      width = ui.box.clientWidth;
      live.grow();
    }
    live.map.layout();
  });
  for (const part of [ui.section, ui.thoughts, ui.bubble, ui.panel, ui.hint]) watcher.observe(part);
  return watcher;
}

/** While there is more of the page behind the answer at the foot, the answer has a ground of its own. */
function watchFoot(live) {
  const { section, panel } = live.ui;
  const look = () => {
    const page = document.documentElement;
    section.classList.toggle('scrolls-under', page.scrollHeight - innerHeight - scrollY > 4);
  };
  const watcher = onResize(look);
  for (const part of [document.body, section, panel]) watcher.observe(part);
  window.addEventListener('scroll', look, { passive: true });
  return () => {
    watcher.disconnect();
    window.removeEventListener('scroll', look);
  };
}

export function openLive(view, first, showSummary) {
  const mark = voiceMark(); // beside the friend: it moves with their voice, and shows when they react
  const friend = createFriend(first.friend, { mood: first.line.mood, onVoice: mark.level });
  const live = { act: 0, running: false, recapOn: false, hintAway: false, opener: '', sentAt: 0, friend, mark };
  live.who = friendName(first.friend);
  readings(live);
  live.set(first);
  const { s } = live;
  live.code = s.code
    ? createCodeSide(s.code.lines, {
        map: () => live.s.map,
        asked: () => live.s.map.find((p) => p.id === live.asked()),
        line: () => live.ui?.lineText.textContent || '',
      })
    : null;
  live.ui = laySession(live.who, friend, mark, live.code);
  live.draw = () => draw(live);
  live.map = new PointMap(live);
  live.lines = new Lines(live);
  live.talk = new Talk(live);
  live.mic = new Mic(live);
  const log = createLog(live, () => drawFlag(live));
  const { ui } = live;
  ui.section.append(log.el);
  view.append(ui.section);
  if (ui.strip) showCurrent(ui.strip);
  listenToBox(live);
  showsMore(ui.hint);
  for (const link of [ui.log, ui.logAgain]) link.addEventListener('click', () => log.open());
  ui.done.addEventListener('click', () => live.talk.finish());
  ui.see.addEventListener('click', () => showSummary(live.s));
  const watcher = watchSizes(live);
  const leaveFoot = watchFoot(live);
  live.sight = keepInSight(ui.speech, ui.panel);

  live.newLine = true; // the line on show when the screen opens
  live.draw();
  friend.warm(FIRST_CLIPS);
  if (s.pending) {
    live.lines.think(); // reloaded in the middle of a turn
    live.talk.reply();
  } else if (app.started.delete(s.id)) live.lines.actOut();
  else live.lines.rest();
  if (matchMedia('(min-width: 900px)').matches) ui.box.focus({ preventScroll: true });
  return () => {
    live.lines.destroy();
    live.map.destroy();
    live.mic.destroy();
    watcher.disconnect();
    leaveFoot();
    live.sight.stop();
    roomTone(false);
    friend.destroy();
  };
}
