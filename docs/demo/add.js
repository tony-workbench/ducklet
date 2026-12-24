// "Add your own code": a program of the learner's becomes a problem to write again from the first line.

import { app, friendName, loadLessons, post } from './api.js';
import { h, pause } from './dom.js';
import { MAX_CODE, MAX_PROBLEM, MAX_TITLE, over } from './limits.js';
import { backLine, button, errorLine, linkButton, tabIndents, working } from './parts.js';
import { common } from './strings.js';
import { addCode as words } from './strings-code.js';

const SEEN_MS = 600; // "Added" is on screen this long before the problem opens

const field = (label, control) =>
  h('div', { class: 'field' }, h('label', { class: 'field-label', for: control.id, text: label }), control);

export async function addCodeScreen(view, _arg, ctx) {
  const title = h('input', { id: 'add-title', type: 'text', placeholder: words.namePlaceholder });
  const problem = h('textarea', { id: 'add-problem', rows: '4', placeholder: words.whatPlaceholder });
  const code = h('textarea', {
    id: 'add-program',
    class: 'editor',
    rows: '12',
    spellcheck: 'false',
    autocapitalize: 'off',
    placeholder: words.programPlaceholder,
  });
  tabIndents(code);
  const error = errorLine();
  const note = h('p', { class: 'note', role: 'status' });
  const go = button({ type: 'submit', text: words.go });

  async function add() {
    const long =
      over(title.value.trim(), MAX_TITLE) || over(problem.value.trim(), MAX_PROBLEM) || over(code.value, MAX_CODE);
    if (long) {
      error.show(common.tooLong(long));
      return;
    }
    error.show('');
    go.disabled = true;
    const restore = working(go, words.making);
    note.textContent = words.note;
    const res = await post('/code/add', { title: title.value, problem: problem.value, code: code.value });
    if (!ctx.alive()) return;
    go.disabled = false;
    restore();
    note.textContent = res.ok ? words.added : '';
    if (res.ok) await open(res.data.lesson);
    else error.show(res.error);
  }

  async function open(lesson) {
    const [made] = await Promise.all([post('/code', { lesson, friend: app.friend }), loadLessons(), pause(SEEN_MS)]);
    if (ctx.alive()) ctx.go(made.ok ? `code/${made.data.id}` : 'home');
  }

  const form = h(
    'form',
    {
      class: 'add-code',
      onsubmit: (e) => {
        e.preventDefault();
        if (!go.disabled) add();
      },
    },
    field(words.name, title),
    field(words.what, problem),
    field(words.program, code),
    h('p', { class: 'note', text: words.hidden(friendName(app.friend)) }),
    error.el,
    h('div', { class: 'actions' }, go, linkButton({ kind: 'text', href: '#home', text: words.cancel })),
    note,
  );
  view.append(h('div', { class: 'page narrow' }, backLine(), h('h1', { text: words.title }), form));
  return null;
}
