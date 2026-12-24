// Pick a friend: the five of them side by side. A press has them wave and say hello in their own voice.

import { app, friendName, loadLessons, saveSettings, voice } from './api.js';
import { h, trouble } from './dom.js';
import { createFriend } from './friend.js';
import { button, errorLine, working } from './parts.js';
import { pick as words } from './strings.js';

/** They wave and, as soon as their voice is in, say hello in it. Only the friend picked last speaks. */
function createHello(friends) {
  let turn = 0;
  return async (friend) => {
    const my = ++turn;
    for (const other of friends) {
      if (other !== friend) other.stop();
      other.quiet();
    }
    friend.play('wave');
    const hello = app.friends[friend.id]?.hello || '';
    const blob = hello ? await voice(hello, friend.id, 'warm') : null;
    if (blob && my === turn && friend.el.isConnected) friend.say(blob, 'warm');
  };
}

function friendCard(friend, onclick) {
  const warm = () => friend.warm(['wave']); // the waves are large: only of a friend that is pointed at
  return h(
    'button',
    {
      type: 'button',
      class: 'pick-one',
      data: { friend: friend.id },
      onclick,
      onpointerenter: warm,
      onfocus: warm,
    },
    friend.el,
    h('span', { class: 'pick-name', text: friendName(friend.id) }),
  );
}

export async function pickScreen(view, _arg, ctx) {
  if (!Object.keys(app.friends).length) {
    const r = await loadLessons();
    if (!ctx.alive()) return null;
    if (!r.ok) {
      view.append(trouble(r));
      return null;
    }
  }
  let chosen = app.friend;
  const friends = Object.keys(app.friends).map((id) => createFriend(id, { card: true }));
  const greet = createHello(friends);
  const error = errorLine();
  const tag = h('p', { class: 'pick-tag', 'aria-live': 'polite' });
  const go = button({ size: 'large', class: 'study', onclick: save });
  const cards = friends.map((friend) =>
    friendCard(friend, () => {
      chosen = friend.id;
      mark();
      greet(friend);
    }),
  );

  function mark() {
    error.show('');
    cards.forEach((card, i) => card.setAttribute('aria-pressed', String(friends[i].id === chosen)));
    go.hidden = !chosen;
    go.textContent = chosen ? words.go(friendName(chosen)) : '';
    tag.textContent = (chosen && app.friends[chosen]?.tagline) || '';
  }

  async function save() {
    go.disabled = true;
    const restore = working(go, words.saving);
    const r = await saveSettings({ friend: chosen });
    if (!ctx.alive()) return;
    go.disabled = false;
    restore();
    if (r.ok) ctx.go('home');
    else error.show(r.error);
  }

  mark();
  view.append(
    h(
      'div',
      { class: 'page pick' },
      h('h1', { text: words.title }),
      h('p', { class: 'lead', text: words.lead }),
      h('div', { class: 'pick-row' }, cards),
      h('div', { class: 'pick-go' }, tag, go, error.el),
    ),
  );
  return () => friends.forEach((friend) => friend.destroy());
}
