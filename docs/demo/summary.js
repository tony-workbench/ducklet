// How it went: the score, the code (when the session was about code), each part in the learner's own words, the
// hints, the cards that were made, and the next problem of the same kind.

import { app, post, speak } from './api.js';
import { codeEnd } from './code-end.js';
import { daysUntil, h, tidy } from './dom.js';
import { hintsBlock } from './flags.js';
import { createFriend } from './friend.js';
import { button, errorLine, homeLink, linkButton } from './parts.js';
import { beforePlaying, stopPlaying } from './replay.js';
import { common } from './strings.js';
import { summary as words } from './strings-session.js';
import { partsBlock } from './summary-parts.js';

const sayIcon = () => h('span', { class: 'say-icon', 'aria-hidden': 'true' }, h('i'));

/** Read aloud in the friend's voice: the recap, and a card's question (never its answer). One at a time, and the
 *  learner's own recording takes the place of the friend's voice. */
function createReader(friend) {
  let turn = 0;
  let pressed = null;
  const release = () => {
    pressed?.setAttribute('aria-pressed', 'false');
    pressed = null;
  };
  const hush = () => {
    turn += 1;
    friend.quiet();
    release();
  };
  beforePlaying(hush);
  async function read(text, el) {
    const again = pressed === el;
    hush();
    stopPlaying();
    if (again) return;
    const my = turn;
    pressed = el;
    el.setAttribute('aria-pressed', 'true');
    const blob = await speak(text, friend.id);
    if (blob && my === turn && el.isConnected) await friend.say(blob);
    if (my === turn) release();
  }
  return (text, more = {}, ...kids) => {
    const el = h('button', { type: 'button', class: 'say-it', 'aria-pressed': 'false', ...more }, sayIcon(), kids);
    el.addEventListener('click', () => read(text(), el));
    return el;
  };
}

function recapBlock(s, reader) {
  if (!s.recap) return null;
  const line = h('p', { class: 'recap-line', hidden: true, text: s.recap });
  const press = reader(() => s.recap, {}, words.recap);
  press.addEventListener('click', () => {
    line.hidden = false;
  });
  return h('div', { class: 'recap' }, press, line);
}

/** After a problem: the practice problem of the same kind due now (twins.py), as the next thing to do. When an
 *  answer was shown on the way, the problem counts only once it is done. */
function practiceNext(s, ctx) {
  const p = s.code_attempt?.practice;
  if (!p) return null;
  const error = errorLine();
  const go = button({
    text: words.startNext(p.title),
    onclick: async () => {
      go.disabled = true;
      const made = await post('/code', { lesson: p.lesson, friend: app.friend });
      if (!ctx.alive()) return;
      go.disabled = false;
      if (made.ok) ctx.go(`code/${made.data.id}`);
      else error.show(made.error);
    },
  });
  return h(
    'section',
    { class: 'practice-next' },
    h('h2', { text: words.oneMore }),
    h('p', { class: 'note', text: s.code_attempt.owed ? words.owed(s.lesson.title) : words.sameIdea }),
    go,
    error.el,
  );
}

// --- the cards that were made ----------------------------------------------------------------------------

/** The cards that have a question first, then those that are only a name. */
const cardLists = (cards, hasQuestion, row) =>
  [
    [cards.filter(hasQuestion), 'made-list'],
    [cards.filter((card) => !hasQuestion(card)), 'made-list only-names'],
  ].map(([some, name]) => (some.length ? h('ul', { class: name }, some.map(row)) : ''));

function cardsBlock(s, reader, onChange) {
  const el = h('section', { class: 'made' });
  const error = errorLine();
  const canSay = app.voice && app.canTalk;
  let cards = s.cards || [];
  const partName = (card) => card.name || s.mastery.points.find((p) => card.id?.endsWith(`#${p.id}`))?.name || '';
  /** A card without a question of its own only asks to explain its part, and the name is already above it. */
  const frontOf = (card) => (card.front === `Explain: ${partName(card)}` ? '' : tidy(card.front));

  /** A card for a part that was explained, only hesitantly, is an offer: this takes it back. */
  async function decline(card, press) {
    press.disabled = true;
    const r = await post('/cards/decline', { id: card.id });
    if (!el.isConnected) return;
    press.disabled = false;
    error.show(r.ok ? '' : r.error);
    if (!r.ok) return;
    cards = cards.filter((c) => c.id !== card.id);
    draw();
  }

  function offer(card) {
    if (!card.hesitant) return null;
    const press = h('button', { type: 'button', class: 'link', text: words.remove });
    press.addEventListener('click', () => decline(card, press));
    return h('span', { class: 'made-why' }, h('span', { text: words.hesitant }), press);
  }

  const row = (card, n) =>
    h(
      'li',
      { class: card.hesitant ? 'offered' : '', style: `--n:${n}` },
      h(
        'div',
        { class: 'made-top' },
        h('span', { class: 'made-name', text: partName(card) }),
        canSay ? reader(() => card.front, { 'aria-label': words.readQuestion }) : null,
      ),
      frontOf(card) ? h('p', { class: 'made-front', text: frontOf(card) }) : null,
      offer(card),
    );

  function draw() {
    onChange(cards.length);
    if (!cards.length) {
      el.replaceChildren(h('p', { class: 'lead', text: words.noCards }));
      return;
    }
    const days = Math.min(...cards.map((c) => daysUntil(c.due)));
    el.replaceChildren(
      h(
        'div',
        { class: 'made-head' },
        h('h2', { text: words.made(cards.length) }),
        h('span', { class: 'made-when', text: words.backIn(days) }),
      ),
      ...cardLists(cards, frontOf, row),
      error.el,
    );
  }
  draw();
  return el;
}

export function openSummary(view, s, ctx) {
  const m = s.mastery;
  const alone = m.on_your_own === m.total;
  const friend = createFriend(s.friend, { mood: alone ? 'gotit' : 'listening' });
  const reader = createReader(friend);
  const review = linkButton({ kind: 'secondary', href: '#cards', text: common.reviewCards });
  const cards = cardsBlock(s, reader, (n) => {
    review.hidden = !n;
  });
  const end = codeEnd(s);
  view.append(
    h(
      'div',
      { class: 'duo page summary' },
      h(
        'header',
        { class: 'duo-head' },
        h('p', { class: 'kicker', text: words.kicker(s.lesson.title, s.review) }),
        h('h1', { text: words.score(m.on_your_own, m.total) }),
        end.top,
        recapBlock(s, reader),
      ),
      h('div', { class: 'duo-friend' }, friend.el),
      h(
        'div',
        { class: 'duo-body' },
        end.body,
        partsBlock(s),
        hintsBlock(s),
        cards,
        practiceNext(s, ctx),
        h('p', { class: 'actions' }, homeLink(s.code_attempt?.practice ? 'secondary' : 'primary'), review),
      ),
    ),
  );
  if (s.code_attempt && alone) friend.play('cheer'); // every part explained on their own
  window.scrollTo(0, 0);
  return () => {
    stopPlaying();
    beforePlaying(null);
    friend.destroy();
  };
}
