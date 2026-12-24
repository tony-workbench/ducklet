// The code editor: a plain textarea with line numbers beside it.

import { h } from './dom.js';
import { tabIndents } from './parts.js';
import { write as words } from './strings-code.js';

export function createEditor(value, onInput) {
  const box = h('textarea', {
    class: 'editor',
    spellcheck: 'false',
    autocapitalize: 'off',
    autocomplete: 'off',
    'aria-label': words.editor,
    rows: '14',
    wrap: 'off',
  });
  box.value = value;
  const gutter = h('div', { class: 'editor-gutter', 'aria-hidden': 'true' });
  const follow = () => {
    gutter.scrollTop = box.scrollTop;
  };
  // the numbers keep step with the lines and with the scrolling
  const numberLines = () => {
    const n = Math.max(1, box.value.split('\n').length);
    if (gutter.childElementCount !== n) {
      gutter.replaceChildren(...Array.from({ length: n }, (_, i) => h('span', { text: String(i + 1) })));
    }
    follow();
  };
  tabIndents(box);
  box.addEventListener('scroll', follow);
  box.addEventListener('input', () => {
    numberLines();
    onInput();
  });
  numberLines();
  return {
    box,
    el: h('div', { class: 'editor-wrap' }, gutter, box),
    /** Lights the numbers of these lines. */
    light(lines) {
      [...gutter.children].forEach((s, i) => s.classList.toggle('lit', lines.includes(i + 1)));
    },
  };
}
