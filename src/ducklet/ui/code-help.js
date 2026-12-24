// What the friend can put under the editor while you write: a guess about a value, a puzzle, your plan in Python.

import { post } from './api.js';
import { help as words } from './strings-code.js';
import { common } from './strings.js';
import { h } from './dom.js';
import { button } from './parts.js';
import { codePanel } from './code-panel.js';

/** The box opens with a title, a way to close it, and what is in it. */
function open(box, title, ...kids) {
  const close = h('button', {
    type: 'button',
    class: 'link hint-close',
    text: common.close,
    onclick: () => {
      box.hidden = true;
      box.dispatchEvent(new Event('help-moved'));
    },
  });
  box.replaceChildren(
    h('div', { class: 'hint-head' }, h('span', { class: 'hint-title', text: title }), close),
    ...kids,
  );
  box.hidden = false;
  box.dispatchEvent(new Event('help-moved'));
}

/** The last level of help: their own plan in Python, to read next to their sentences. */
export function showCode(box, code) {
  open(box, words.inPython, codePanel(code).el, h('p', { class: 'hint-note', text: words.inPythonNote }));
}

const pairLine = (label, value, cls) =>
  h('p', {}, h('span', { class: 'probe-k', text: label }), h('code', { class: cls, text: value }));

/** Predict, then run: what will this variable be? Marked by code against what the code really does. */
export function showProbe(desk, box, probe) {
  const input = h('input', {
    class: 'hand-input probe-input',
    type: 'text',
    placeholder: '?',
    autocomplete: 'off',
    'aria-label': words.willBe(probe.name),
  });
  const go = button({ type: 'submit', text: words.check });
  const out = h('div', { class: 'probe-result', 'aria-live': 'polite' });
  async function send() {
    if (!input.value.trim() || desk.inLine('probe', go, send)) return;
    go.disabled = true;
    const res = await desk.ask('probe', { said: input.value.trim() });
    go.disabled = false;
    if (!input.isConnected) return; // another step is on the page
    if (!res.ok) {
      desk.fail(res.error, send);
      return;
    }
    input.disabled = true;
    go.hidden = true;
    out.className = `probe-result ${res.data.mark === 'right' ? 'pass' : 'fail'}`;
    out.replaceChildren(
      pairLine(words.makes, res.data.real, 'probe-v'),
      pairLine(words.needs, res.data.plan, 'probe-v plan'),
    );
    desk.say(res.data.said, 'curious');
  }
  const form = h(
    'form',
    {
      class: 'probe',
      onsubmit: (e) => {
        e.preventDefault();
        send();
      },
    },
    h(
      'p',
      { class: 'probe-ask' },
      words.with,
      h('code', { text: probe.call }),
      words.whatIs,
      h('code', { text: probe.name }),
      probe.at ? words.nth(probe.nth) : words.atStart,
    ),
    h('div', { class: 'probe-row' }, input, go),
    out,
  );
  open(box, words.guess, form);
  input.focus();
}

/** `order` with the item `key` moved to where `target` is. */
export function movedTo(order, key, target) {
  const to = order.indexOf(target);
  const rest = order.filter((x) => x !== key);
  rest.splice(to, 0, key);
  return rest;
}

function puzzleLine(puzzle, key, n) {
  const { order, pieces } = puzzle;
  const move = (step, label, text, disabled) =>
    h('button', {
      type: 'button',
      class: 'link',
      'aria-label': label,
      text,
      disabled,
      onclick: () => puzzle.set(movedTo(order, key, order[n + step])),
    });
  return h(
    'li',
    {
      class: `parsons-line${puzzle.right.includes(key) ? ' right' : ''}`,
      draggable: 'true',
      style: `padding-left:${12 + pieces[key].indent * 24}px`,
      ondragstart: () => {
        puzzle.dragging = key;
      },
      ondragover: (e) => e.preventDefault(),
      ondrop: (e) => {
        e.preventDefault();
        if (puzzle.dragging && puzzle.dragging !== key) puzzle.set(movedTo(order, puzzle.dragging, key));
      },
    },
    h('span', { class: 'parsons-text', text: pieces[key].text }),
    h(
      'span',
      { class: 'parsons-move' },
      move(-1, words.up, '↑', n === 0),
      move(1, words.down, '↓', n === order.length - 1),
    ),
  );
}

/** The solution's lines, shuffled, to put in order; the server says which are in place. */
export function showPuzzle(desk, box, pieces) {
  const list = h('ol', { class: 'parsons', 'aria-label': words.puzzleList });
  const note = h('p', { class: 'hint-note', 'aria-live': 'polite' });
  const puzzle = {
    order: pieces.map((p) => p.key),
    pieces: Object.fromEntries(pieces.map((p) => [p.key, p])),
    right: [],
    dragging: null,
    draw() {
      list.replaceChildren(...puzzle.order.map((key, n) => puzzleLine(puzzle, key, n)));
    },
    set(order) {
      Object.assign(puzzle, { order, right: [], dragging: null });
      puzzle.draw();
    },
  };
  async function mark() {
    const res = await post(`/code/${desk.a.id}/puzzle`, { order: puzzle.order });
    if (!list.isConnected) return;
    if (!res.ok) {
      desk.fail(res.error, mark);
      return;
    }
    puzzle.right = res.data.right;
    puzzle.draw();
    note.textContent = res.data.done ? words.inOrder : words.inPlace(puzzle.right.length, puzzle.order.length);
  }
  const check = button({ size: 'small', text: words.checkOrder, onclick: mark });
  puzzle.draw();
  open(box, words.puzzle, list, h('div', { class: 'puzzle-foot' }, check, note));
}
