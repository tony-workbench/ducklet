// Draws every shared piece in every state with the page's own modules, so the examples cannot drift from the app.

import { h } from '../demo/dom.js';
import { createFriend } from '../demo/friend.js';
import { button, errorLine, thinkingDots, withTip } from '../demo/parts.js';
import { bubble } from '../demo/session-parts.js';
import { stepsStrip } from '../demo/steps.js';

const page = document.querySelector('.examples');
const row = (what, ...kids) => h('div', { class: 'row' }, h('span', { class: 'what', text: what }), ...kids);
const section = (title, ...rows) => page.append(h('section', {}, h('h2', { text: title }), ...rows));
const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

const swatch = (name) => {
  const box = h('i');
  box.style.background = `var(${name})`;
  return h('span', { class: 'swatch' }, box, h('span', { text: name.slice(2) }), h('span', { text: token(name) }));
};
const inFont = (name) => {
  const el = h('span', { text: 'The friend asks one question' });
  el.style.font = `var(${name})`;
  return row(name.slice(2), el);
};

section(
  'Colour',
  row('Ground', ...['--hall', '--surface', '--surface-2', '--surface-3', '--line', '--edge'].map(swatch)),
  row('Text', ...['--ink', '--ink-2', '--ink-3'].map(swatch)),
  row('Accent and focus', ...['--accent', '--accent-active', '--focus'].map(swatch)),
  row('How it stands', ...['--good', '--warn', '--bad'].map(swatch)),
);

section('Type', ...['--h1', '--h2', '--h3', '--h4', '--h5', '--body-lg', '--body-md', '--body-sm'].map(inFont));

section(
  'Space',
  ...['--xxs', '--xs', '--sm', '--md', '--lg', '--xl', '--xxl', '--section'].map((name) => {
    const bar = h('span', { class: 'space' });
    bar.style.width = `var(${name})`;
    return row(`${name.slice(2)} ${token(name)}`, bar);
  }),
);

const KINDS = ['primary', 'secondary', 'text'];
for (const size of ['large', 'medium', 'small']) {
  section(
    `Buttons, ${size}`,
    row('Usual', ...KINDS.map((kind) => button({ kind, size, text: 'Next step' }))),
    row('Disabled', ...KINDS.map((kind) => button({ kind, size, text: 'Next step', disabled: true }))),
    row(
      'Round',
      ...KINDS.map((kind) =>
        h('button', { type: 'button', class: `btn-circular-${size}-${kind}`, 'aria-label': 'Close', text: '×' }),
      ),
    ),
  );
}

section(
  'Boxes to type in',
  row('One line', h('input', { class: 'fill', 'aria-label': 'Name', placeholder: 'Count vowels…' })),
  row('Filled', h('input', { class: 'fill', 'aria-label': 'Name', value: 'Digit sum' })),
  row('Disabled', h('input', { class: 'fill', 'aria-label': 'Name', value: 'Digit sum', disabled: true })),
  row(
    'Several lines',
    h('div', { class: 'fill' }, h('textarea', { class: 'say-box', rows: '3', 'aria-label': 'Answer' })),
  ),
  row(
    'A list',
    h(
      'select',
      { class: 'fill', 'aria-label': 'Voice service' },
      h('option', { text: 'Gemini' }),
      h('option', { text: 'ElevenLabs' }),
    ),
  ),
  row(
    'A tick',
    h(
      'label',
      { class: 'check' },
      h('input', { type: 'checkbox', checked: true }),
      h('span', { text: 'Listening reactions' }),
    ),
  ),
);

const speech = (text, thinking = false) =>
  h(
    'div',
    { class: `speech fill${thinking ? ' waiting' : ''}`, data: { friend: 'mia' } },
    text ? h('p', { class: 'speech-text', text }) : null,
    thinking ? thinkingDots('Mia is thinking').el : null,
  );
section(
  'The friend',
  row(
    'In their light',
    ...['leo', 'rin', 'kai', 'roxy', 'mia'].map((id) =>
      h('div', { class: 'lit-card duo-friend', data: { friend: id } }, createFriend(id).el),
    ),
  ),
  row('Their line', speech('Wait, so what is in the total after the first number?')),
  row('Thinking', speech('', true)),
);

const point = (status, more = {}) => ({ id: status, status, hint: 0, name: '', label: '', quote: '', ...more });
const thought = (what, p) => row(what, h('span', { class: 'thought' }, bubble(p).el));
section(
  'Thoughts',
  thought('Not heard yet', point('unseen')),
  thought('Clear', point('clear', { name: 'Start at zero' })),
  thought('Fuzzy', point('vague', { label: 'it adds them up somehow' })),
  thought('Wrong, with two hints', point('wrong', { label: 'the last digit comes first', hint: 2 })),
);

const failed = errorLine();
failed.show('That took too long.', () => {});
const problem = errorLine();
problem.show('Ducklet is not answering. Start it with “ducklet serve”, then try again.');
section(
  'Small pieces',
  row(
    'Badges',
    h('span', { class: 'badge', data: { kind: 'done' }, text: 'Tests pass' }),
    h('span', { class: 'badge', data: { kind: 'owed' }, text: 'Due today' }),
  ),
  row(
    'Hint',
    withTip(button({ kind: 'secondary', size: 'small', text: 'Point here' }), 'It says what the button does', 'right'),
  ),
  row('Error', problem.el),
  row('Error, with a way on', failed.el),
  row('Note', h('p', { class: 'note', text: 'Saved.' })),
  row('Link', h('a', { class: 'link', href: '#', text: 'Skill map' })),
);

section('The steps', row('On Write', stepsStrip('write', ['understand', 'plan'])));
