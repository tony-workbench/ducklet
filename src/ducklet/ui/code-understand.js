// Step 1, Understand: work one test out by hand. Code marks the answer; no model is asked.

import { code as codeWords, understand as words } from './strings-code.js';
import { h } from './dom.js';
import { MAX_ANSWER_TEXT, MAX_WORKING, over } from './limits.js';
import { button, working } from './parts.js';
import { common } from './strings.js';

const isNumber = (text) => /^-?\d+(\.\d+)?$/.test(String(text || '').trim());
const sentence = (value) => (/[.!?…]$/.test(String(value).trim()) ? value : `${value}.`); // no "Ada!."

/** The test the friend asks about: the one whose call is in the question, else the first. */
export function handTest(a) {
  const call = a.hand || '';
  const named = (t) => {
    const inner = (t.call || '').replace(/^print\((.*)\)$/s, '$1').trim();
    return (inner && call && call.includes(inner)) || (t.stdin && call === `typing "${t.stdin.trim()}"`);
  };
  return a.tests.find(named) || a.tests[0];
}

function answerBox(call) {
  const box = h('input', {
    class: 'hand-input big',
    type: 'text',
    placeholder: '?',
    'aria-label': words.gives(call),
    autocomplete: 'off',
  });
  // it grows with what is typed (its style sheet caps it at the row), so a long answer is never cut off
  box.addEventListener('input', () => {
    box.style.width = `${Math.max(3, box.value.length + 2)}ch`;
  });
  return box;
}

/** What came of the answer: the line and, once it is worked out, the way on. */
function resultLine(desk) {
  const el = h('div', { class: 'hand-result', 'aria-live': 'polite' });
  const next = button({ text: words.next, onclick: () => desk.open.plan() });
  return {
    el,
    next,
    show(good, text) {
      el.className = `hand-result ${good ? 'pass' : 'fail'}`;
      el.replaceChildren(h('p', { text }), ...(desk.a.understood ? [next] : []));
    },
  };
}

async function check(desk, value, how, go, result) {
  const said = value.value.trim();
  if (!said) return;
  const long = over(said, MAX_ANSWER_TEXT) || over(how.value.trim(), MAX_WORKING);
  desk.fail(long ? common.tooLong(long) : '');
  if (long) return;
  const again = () => check(desk, value, how, go, result);
  if (desk.inLine('understand', go, again)) return;
  go.disabled = true;
  const restore = working(go, codeWords.checking);
  const res = await desk.ask('understand', { said, how: how.value.trim() });
  restore();
  go.disabled = false;
  const here = value.isConnected; // else another step is on the page: nothing is drawn over it
  if (!res.ok) {
    if (here) desk.fail(res.error, again);
    return;
  }
  const { mark, expect, said: line, done } = res.data;
  const right = mark === 'right';
  if (done) Object.assign(desk.a, { understood: true, step: 'plan' });
  if (!here) return;
  desk.a.said = line;
  if (done) {
    desk.header('understand');
    result.show(right, right ? words.yes(sentence(expect)) : words.gave(sentence(expect)));
    result.next.focus({ preventScroll: true });
  } else result.show(false, words.no(said));
  desk.say(line, right ? 'warm' : 'curious', right ? 'gotit' : '');
}

export function showUnderstand(desk) {
  const { a, place } = desk;
  desk.header('understand');
  desk.act++;
  place.side.className = 'code-side';
  const call = a.hand || '';
  const value = answerBox(call);
  const how = h('textarea', {
    id: 'hand-how',
    class: 'hand-input',
    rows: '2',
    placeholder: isNumber(handTest(a)?.expect) ? words.howNumber : words.howWords,
  });
  const go = button({ type: 'submit', text: words.check });
  const result = resultLine(desk);
  if (a.understood) result.show(true, words.done);
  const form = h(
    'form',
    {
      class: 'work-by-hand',
      onsubmit: (e) => {
        e.preventDefault();
        check(desk, value, how, go, result);
      },
    },
    h(
      'div',
      { class: 'equation' },
      call ? h('code', { class: 'eq-call', text: call }) : null,
      h('span', { class: 'eq-answer' }, h('span', { class: 'eq-sign', 'aria-hidden': 'true', text: '=' }), value),
    ),
    h('label', { class: 'field-label', for: how.id, text: words.how }),
    how,
    h('div', { class: 'actions' }, go),
    result.el,
  );
  desk.setStatus('');
  place.statusAct.replaceChildren();
  place.sideSlot.replaceChildren();
  place.work.className = 'code-work understand';
  place.work.replaceChildren(
    h(
      'section',
      { class: 'panel problem-card', 'aria-label': codeWords.problem },
      h('h2', { class: 'ask-title', text: words.title }),
      h('p', { class: 'problem-text', text: a.problem }),
      form,
    ),
    place.side,
  );
  desk.friend.stop();
  desk.friend.setMood('listening');
  // the friend asks it in their own words; the card's title only names the task
  desk.showLine(a.said || a.ask || '');
  value.focus({ preventScroll: true });
}
