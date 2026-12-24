// "Earlier messages": the whole conversation in a drawer, with the flag on each line of the friend.

import { h, richText, showsMore } from './dom.js';
import { flagButton } from './flags.js';
import { common } from './strings.js';
import { session as words } from './strings-session.js';

function entryRow(s, entry, i, who) {
  if (entry.who === 'hint') return h('li', { class: 'log-hint', text: words.steppedIn(who, entry.level) });
  const mine = entry.who === 'you';
  return h(
    'li',
    { class: mine ? 'log-you' : 'log-friend' },
    h('span', { class: 'log-who', text: mine ? words.you : who }, mine || !entry.turn ? null : flagButton(s, i)),
    mine ? richText(entry.text, 'log-own') : h('p', { text: entry.text }),
  );
}

/** `closed` runs when the drawer closes: a line flagged in it shows as flagged under the bubble too. */
export function createLog(live, closed) {
  const list = showsMore(h('ol', { class: 'log' }));
  const close = h('button', {
    type: 'button',
    class: 'btn-circular-small-secondary close',
    'aria-label': common.close,
    onclick: () => drawer.close(),
  });
  const drawer = h(
    'dialog',
    { class: 'drawer', 'aria-label': words.earlier },
    h('div', { class: 'drawer-head' }, h('h2', { text: words.earlier }), close),
    list,
  );
  drawer.addEventListener('click', (e) => {
    if (e.target === drawer) drawer.close();
  });
  drawer.addEventListener('close', closed);
  return {
    el: drawer,
    open() {
      list.replaceChildren(...live.s.log.map((entry, i) => entryRow(live.s, entry, i, live.who)));
      drawer.showModal();
      list.scrollTop = list.scrollHeight;
    },
  };
}
