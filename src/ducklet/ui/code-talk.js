// The box to talk to the friend while planning and writing. Saying you are stuck makes them step in: the server
// decides how much they help. What is sent while the friend is busy goes out right after.

import { code as words } from './strings-code.js';
import { common } from './strings.js';
import { autoGrow, h } from './dom.js';
import { MAX_HELP_MESSAGE, over } from './limits.js';
import { button, enterSends, working } from './parts.js';

const SENT_MS = 1200;

/** `ask(message, again)` sends it and resolves to whether it got through; a message that did not stays in the box,
 *  and `again` sends what is in the box. */
export function talkBox(desk, placeholder, ask) {
  const box = h('textarea', { class: 'say-box', rows: '1', placeholder, 'aria-label': words.talkTo(desk.who) });
  const grow = autoGrow(box);
  const go = button({ type: 'submit', kind: 'secondary', class: 'send', text: common.send });
  const next = h('p', { class: 'say-next', role: 'status', hidden: true });
  let timer = 0;
  let waiting = ''; // what was sent while the friend was busy, one message after another

  const waitFor = (message) => {
    waiting = message;
    next.textContent = message ? common.sayNext(message) : '';
    next.hidden = !message;
  };

  async function send(message) {
    waitFor('');
    clearTimeout(timer);
    const restore = working(go, common.sending);
    const sent = await ask(message, submit);
    restore(sent ? common.sent : common.send);
    if (sent) {
      timer = setTimeout(() => {
        go.textContent = common.send;
      }, SENT_MS);
      return;
    }
    box.value = [message, box.value].filter(Boolean).join(' ');
    grow();
  }

  function submit() {
    if (!box.value.trim()) return;
    const message = [waiting, box.value.trim()].filter(Boolean).join(' ');
    const extra = over(message, MAX_HELP_MESSAGE);
    desk.fail(extra ? common.tooLong(extra) : '');
    if (extra) return;
    box.value = '';
    grow();
    if (desk.later('talk', () => box.isConnected && waiting && send(waiting))) waitFor(message);
    else send(message);
  }

  const form = h(
    'form',
    {
      class: 'say',
      onsubmit: (e) => {
        e.preventDefault();
        submit();
      },
    },
    box,
    go,
  );
  enterSends(box, submit);
  return h('div', { class: 'talk' }, form, next);
}
