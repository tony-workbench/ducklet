// Review cards: the question, the learner's own words behind it, and "I knew it" or "Not yet".

import { app, get, post } from './api.js';
import { daysUntil, h, quoted, tidy, trouble } from './dom.js';
import { createFriend } from './friend.js';
import { button, errorLine, homeLink } from './parts.js';
import { cards as words } from './strings-more.js';

const CODE_HEADINGS = ['Your code', 'The problem'];

/** The words a card's question quotes ("Wait, you said "…". Why?"), or ''. */
const quotedIn = (front) => (/["“]([^"”]{6,})["”]/.exec(String(front || '')) || [])[1] || '';
const squash = (text) =>
  String(text || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();

/** Whether the front already shows the learner's words (all of them, or their start). A pure function. */
export function echoes(front, back) {
  const q = squash(quotedIn(front));
  return q.length >= 6 && squash(back).startsWith(q);
}

const label = (text) => h('p', { class: 'then-label', text });
const quote = (text) => h('blockquote', { class: 'card-quote', text: quoted(text) });
const none = () => h('p', { class: 'point-none', text: words.notInWords });

/** The first explanation beside the latest one. */
function compare(history) {
  const side = (name, entry) => h('div', { class: 'then' }, label(name), entry.quote ? quote(entry.quote) : none());
  return h('div', { class: 'compare' }, side(words.firstTime, history[0]), side(words.latest, history.at(-1)));
}

/** The question already quotes the learner's words: only what it left out, if anything. */
function restOf(card) {
  const said = card.back.trim().split(/\s+/);
  const rest = said.slice(squash(quotedIn(card.front)).split(' ').length).join(' ');
  return [rest.length > 8 ? quote(`…${rest}`) : null, label(words.short[card.status] || '')];
}

function answer(card) {
  const history = (card.history || []).filter(Boolean);
  if (history.length >= 2) return compare(history);
  if (!card.back) return none();
  if (echoes(card.front, card.back)) return restOf(card);
  const lead = card.hesitant ? words.hesitant : words.lead[card.status] || words.saidLast;
  return [label(lead), quote(card.back)];
}

const reread = (card) =>
  card.section && !CODE_HEADINGS.includes(card.section)
    ? h('p', { class: 'point-meta', text: words.reread(card.section) })
    : null;

/** One card. `mark(knew)` saves the answer and returns an error or ''. */
function cardFace(card, friend, mark) {
  const error = errorLine();
  const back = h('div', { class: 'card-back', hidden: true }, answer(card), reread(card));
  const flip = button({ text: words.show });
  const choices = [
    button({ text: words.knewIt, onclick: () => press(true) }),
    button({ kind: 'secondary', text: words.notYet, onclick: () => press(false) }),
  ];
  const grade = h('p', { class: 'actions', hidden: true }, choices);
  flip.addEventListener('click', () => {
    back.hidden = false;
    flip.hidden = true;
    grade.hidden = false;
    friend?.setMood('listening');
    choices[0].focus();
  });
  async function press(knew) {
    for (const choice of choices) choice.disabled = true;
    const failed = await mark(knew);
    if (!failed) return;
    for (const choice of choices) choice.disabled = false;
    error.show(failed);
  }
  const el = [
    h(
      'article',
      { class: 'card' },
      h('p', { class: 'card-front', text: tidy(card.front) }),
      h('p', { class: 'card-ask', text: words.askYourself }),
      back,
    ),
    h('p', { class: 'actions' }, flip),
    grade,
    error.el,
  ];
  return { el, flip };
}

export async function cardsScreen(view, _arg, ctx) {
  const r = await get('/cards');
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  const all = [...r.data.cards].sort((a, b) => a.due - b.due);
  const friend = app.friend ? createFriend(app.friend) : null;
  const head = h('header', { class: 'duo-head' });
  const body = h('div', { class: 'duo-body' });
  view.append(
    h('div', { class: 'duo page' }, head, friend ? h('div', { class: 'duo-friend' }, friend.el) : null, body),
  );
  const say = (title, lead, ...actions) => {
    head.replaceChildren(h('h1', { text: title }));
    body.replaceChildren(h('p', { class: 'lead', text: lead }), h('p', { class: 'actions' }, homeLink(), actions));
  };

  function nothing() {
    if (!all.length) {
      say(words.none, words.noneLead);
      return;
    }
    const days = Math.min(...all.map((c) => daysUntil(c.due)));
    const practise = button({ kind: 'secondary', text: words.practise, onclick: () => run(all) });
    say(words.noneDue, words.nextDue(all.length, days), practise);
  }

  function run(queue, index = 0, known = 0) {
    if (index >= queue.length) {
      friend?.setMood('gotit');
      say(words.finished, words.knew(known, queue.length));
      return;
    }
    const card = queue[index];
    friend?.setMood('curious');
    head.replaceChildren(
      h('p', { class: 'kicker', text: card.title }),
      h('h1', { class: 'card-count', text: words.position(index + 1, queue.length) }),
    );
    const face = cardFace(card, friend, async (knew) => {
      const res = await post('/cards/grade', { id: card.id, due: card.due, knew });
      if (!ctx.alive()) return '';
      if (!res.ok) return res.error;
      run(queue, index + 1, known + (knew ? 1 : 0));
      return '';
    });
    body.replaceChildren(...face.el);
    face.flip.focus({ preventScroll: true });
  }

  const due = all.filter((c) => c.due <= Date.now() / 1000);
  if (due.length) run(due);
  else nothing();
  return () => friend?.destroy();
}
