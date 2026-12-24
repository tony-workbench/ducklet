// The controls the Settings cards share.

import { h } from './dom.js';
import { settings as words } from './strings-more.js';

export const field = (control, label, ...more) =>
  h('div', { class: 'field' }, h('label', { for: control.id, text: label }), control, more);

export const textInput = (id, value, type = 'text') =>
  h('input', { id, type, value: value || '', autocomplete: 'off', spellcheck: 'false' });

export function select(id, options, value) {
  const el = h(
    'select',
    { id },
    options.map(([key, text]) => h('option', { value: key, text })),
  );
  el.value = value;
  return el;
}

export const checkbox = (id, checked, text, onchange) => {
  const box = h('input', { type: 'checkbox', id, checked: !!checked, onchange });
  return { box, el: h('label', { class: 'check', for: id }, box, h('span', { text })) };
};

/** A row of choices, one of them pressed. `current()` says which, after `choose(value)` has run. */
export function choices(label, options, current, choose) {
  const buttons = options.map(([value, text]) =>
    h('button', {
      type: 'button',
      text,
      data: { value },
      onclick: async () => {
        await choose(value);
        draw();
      },
    }),
  );
  const draw = () => buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === current())));
  draw();
  return h('div', { class: 'seg', role: 'group', 'aria-label': label }, buttons);
}

export const advanced = (...kids) => h('details', { class: 'advanced' }, h('summary', { text: words.advanced }), kids);
