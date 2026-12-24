// The recorded demo opens here: working code, one question about it, and a friend who gets the answer. It plays once,
// in about six seconds, and stops. With reduced motion the last picture stands still from the start.

import { friendName } from './api.js';
import { createFriend } from './friend.js';
import { h, reducedMotion } from './dom.js';
import { highlight } from './highlight.js';
import { linkButton } from './parts.js';
import { demo } from './strings-more.js';

const WHO = 'mia';
const CODE = [
  'def digit_sum(n):',
  '    total = 0',
  '    while n > 0:',
  '        total += n % 10',
  '        n = n // 10',
  '    return total',
];
const ASKED = CODE.indexOf('        n = n // 10');
/** What happens when, in milliseconds from the start: how far the picture is (`data-at`), and what the friend does. */
const MOMENTS = [
  { ms: 700, at: 1, mood: 'curious', clip: 'talk-curious' },
  { ms: 2600, at: 2, mood: 'listening', clip: 'listen' },
  { ms: 4400, at: 3, mood: 'gotit', clip: 'gotit' },
];

const codeCard = () =>
  h(
    'pre',
    { class: 'intro-code' },
    highlight(CODE).map((pieces, i) =>
      h(
        'span',
        { class: `intro-line${i === ASKED ? ' asked' : ''}` },
        pieces.map(([kind, text]) => h('span', { class: kind ? `tok-${kind}` : null, text })),
      ),
    ),
  );

/** A line of the talk, with who says it. */
const line = (kind, who, text) => h('p', { class: kind }, h('b', { text: who }), text);

export function introScreen(view) {
  const words = demo.intro;
  const name = friendName(WHO);
  const friend = createFriend(WHO, { mood: reducedMotion() ? 'gotit' : 'listening' });
  const scene = h(
    'div',
    { class: 'intro-scene', data: { at: reducedMotion() ? MOMENTS.length : 0 } },
    codeCard(),
    h('div', { class: 'intro-friend', data: { friend: WHO } }, friend.el),
    h(
      'div',
      { class: 'intro-talk' },
      line('theirs', name, words.asks),
      line('yours', words.you, words.answers),
      line('theirs clear', name, words.gets),
    ),
  );
  view.append(
    h(
      'div',
      { class: 'page intro' },
      h('h1', null, words.title, ' ', h('strong', { text: words.question })),
      scene,
      linkButton({ size: 'large', class: 'intro-go', href: '#pick', text: words.go }),
    ),
  );
  if (reducedMotion()) return () => friend.destroy();
  friend.warm(MOMENTS.map((moment) => moment.clip));
  const timers = MOMENTS.map(({ ms, at, mood, clip }) =>
    setTimeout(() => {
      scene.dataset.at = String(at);
      friend.setMood(mood);
      friend.play(clip);
    }, ms),
  );
  return () => {
    timers.forEach(clearTimeout);
    friend.destroy();
  };
}
