// What the friend holds up when they step in: the part of the code or handout, the sentence with gaps (when no
// model taught it on another example), the notes. A nudge or a taught example is the friend's line itself.

import { h, richText } from './dom.js';
import { hint as words } from './strings-session.js';

function gaps(text) {
  const parts = String(text).split(/_{2,}/);
  return h(
    'p',
    { class: 'hint-text' },
    parts.map((part, i) => [
      part,
      i < parts.length - 1 ? h('span', { class: 'blank', role: 'img', 'aria-label': words.gap }) : null,
    ]),
  );
}

const BODY = {
  section: (hint) => [
    hint.heading ? h('h3', { class: 'hint-heading', text: hint.heading }) : null,
    h('div', { class: 'hint-text long' }, richText(hint.text)),
  ],
  blanks: (hint) => [gaps(hint.text)],
  told: (hint) => [
    h('p', { class: 'hint-text', text: hint.text }),
    h('p', { class: 'hint-note', text: words.yourWay }),
  ],
};

export const hasCard = (hint) => !!hint?.text && hint.kind !== 'direction';

/** Fills the card, or hides it. `putAway` runs when the learner closes it. */
export function drawHint(card, hint, who, away, putAway) {
  card.hidden = !hasCard(hint) || away;
  if (card.hidden) {
    card.replaceChildren();
    return;
  }
  card.dataset.kind = hint.kind;
  const title = Object.hasOwn(BODY, hint.kind) ? words[hint.kind](who) : words.other(who);
  const body = BODY[hint.kind]?.(hint) || [h('p', { class: 'hint-text', text: hint.text })];
  card.replaceChildren(
    h(
      'div',
      { class: 'hint-head' },
      h('span', { class: 'hint-title', text: title }),
      h('button', { type: 'button', class: 'link hint-close', text: words.away, onclick: putAway }),
    ),
    ...body.filter(Boolean),
  );
}
