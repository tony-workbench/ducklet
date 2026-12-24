// Home: the one problem to do now, big, with its start button. Under it the rest of the path, and more problems.

import { app, friendName, isDemo, loadLessons, post } from './api.js';
import { h, trouble } from './dom.js';
import { createFriend } from './friend.js';
import { button, errorLine, linkButton } from './parts.js';
import { common, home as words } from './strings.js';

// 'mine' holds the learner's own lessons
const setTitle = (id) => (id === 'mine' ? words.mine : id.replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase()));

/** "Tuesday 9 December" for a practice problem's day ("2026-12-09"). */
const dayName = (iso) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

/** What a problem still owes before it counts, in words, or ''. */
function owedWords(id) {
  const owes = app.practice.owes?.[id] || [];
  if (owes.length === 2) return words.owesBoth;
  if (!owes.length) return '';
  return owes[0] === 'explain' ? words.owesExplain : words.owesPractice;
}

function lessonRow(lesson, start, n = 0) {
  const passed = app.passed.has(lesson.id);
  const owed = passed ? '' : owedWords(lesson.id);
  return h(
    'article',
    { class: 'lesson', data: { explained: String(passed) } },
    h(
      'button',
      { type: 'button', class: 'lesson-go', onclick: () => start(lesson.id) },
      n
        ? h('span', { class: 'lesson-step', text: String(n) })
        : h('span', { class: 'lesson-dot', 'aria-hidden': 'true' }),
      h('span', { class: 'lesson-title', text: lesson.title }),
      passed ? h('span', { class: 'badge', data: { kind: 'done' }, text: words.passed }) : null,
      owed ? h('span', { class: 'badge', data: { kind: 'owed' }, text: owed }) : null,
    ),
  );
}

/** The page's one message: a practice problem due today, else the next problem, else the plain question. */
function headline(next, drill, start) {
  const go = (id, title) =>
    button(
      { size: 'large', class: 'next-go lesson-go', onclick: () => start(id) },
      words.start,
      h('span', { class: 'sr', text: ` ${title}` }),
    );
  if (drill) {
    const label = drill.required ? words.practiceOwed(drill.source_title) : words.practice(drill.source_title);
    const more = app.practice.due.length - 1;
    return h(
      'div',
      { class: 'next-up practice' },
      h('p', { class: 'next-label', text: label }),
      h('h1', { text: drill.title }),
      go(drill.lesson, drill.title),
      more ? h('p', { class: 'practice-more', text: words.practiceMore(more) }) : null,
    );
  }
  if (!next) return h('h1', { text: words.ask(friendName(app.friend)) });
  return h(
    'div',
    { class: 'next-up' },
    h('p', { class: 'next-label', text: words.next(friendName(app.friend)) }),
    h('h1', { text: next.title }),
    go(next.id, next.title),
  );
}

/** Its tests pass; it may still owe a practice problem before it counts. */
const isSolved = (id) => app.passed.has(id) || app.practice.owed.includes(id);

/** The path without the problem in the big panel: first what is still to do, then what is solved. Each keeps its
 *  place on the path as its number. */
function pathBlocks(path, shown, start) {
  const rows = (solved) =>
    path
      .map((lesson, n) => ({ lesson, n: n + 1 }))
      .filter(({ lesson }) => lesson !== shown && isSolved(lesson.id) === solved)
      .map(({ lesson, n }) => lessonRow(lesson, start, n));
  const block = (name, lessons) =>
    lessons.length
      ? h(
          'section',
          { class: 'set path' },
          h('h2', { class: 'set-name', text: name }),
          h('div', { class: 'lessons' }, lessons),
        )
      : null;
  const allSolved = path.every((lesson) => isSolved(lesson.id));
  return [block(words.path, rows(false)), block(allSolved ? words.pathDone : words.solved, rows(true))];
}

/** Every problem that is not on the path, by set, the learner's own first. */
function moreBlock(path, start) {
  const rest = app.lessons.filter((lesson) => !path.includes(lesson));
  if (!rest.length) return null;
  const sets = new Map();
  for (const lesson of [...rest].sort((a, b) => b.set.startsWith('mine') - a.set.startsWith('mine'))) {
    if (!sets.has(lesson.set)) sets.set(lesson.set, []);
    sets.get(lesson.set).push(lesson);
  }
  const blocks = [...sets].map(([set, lessons]) =>
    h(
      'section',
      { class: 'set' },
      sets.size > 1 ? h('h2', { class: 'set-name', text: setTitle(set) }) : null,
      h(
        'div',
        { class: 'lessons' },
        lessons.map((lesson) => lessonRow(lesson, start)),
      ),
    ),
  );
  if (!path.length) return blocks;
  return h('details', { class: 'more-problems' }, h('summary', { text: words.more(rest.length) }), blocks);
}

function dueLine() {
  if (!(app.due > 0)) return null;
  return h(
    'p',
    { class: 'due' },
    h('span', { text: words.due(app.due) }),
    linkButton({ kind: 'secondary', size: 'small', href: '#cards', text: common.reviewCards }),
  );
}

function laterLine(drill) {
  const { next } = app.practice;
  if (drill || !next) return null;
  return h('p', { class: 'practice-later', text: words.practiceLater(next.title, dayName(next.on)) });
}

/** What the page shows: the path of problems, the next one on it, and the practice problem due today, if any. The
 *  big panel is the one way in to a practice problem: it is not listed with the problems. */
function plan() {
  const byId = new Map(app.lessons.map((lesson) => [lesson.id, lesson]));
  const path = app.path.map((id) => byId.get(id)).filter(Boolean);
  const next = path.find((lesson) => lesson.id === app.featured) || path.find((lesson) => !isSolved(lesson.id));
  return { path, next, drill: app.practice.due[0] };
}

export async function homeScreen(view, _arg, ctx) {
  const r = await loadLessons();
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  if (!app.friend) {
    ctx.go('pick');
    return null;
  }
  const friend = createFriend(app.friend);
  const error = errorLine();
  let starting = false;

  async function start(lesson) {
    if (starting) return;
    starting = true;
    error.show('');
    const made = await post('/code', { lesson, friend: app.friend });
    starting = false;
    if (!ctx.alive()) return;
    if (made.ok) {
      ctx.go(`code/${made.data.id}`);
      return;
    }
    error.show(made.error);
    friend.setMood('sorry');
  }

  const { path, next, drill } = plan();
  view.append(
    h(
      'div',
      { class: 'duo keep page home' },
      h(
        'header',
        { class: 'duo-head' },
        h('div', { class: 'home-top' }, headline(next, drill, start), laterLine(drill)),
        error.el,
        dueLine(),
        app.unread ? h('p', { class: 'note', role: 'status', text: words.unread(app.unread) }) : null,
      ),
      h('div', { class: 'duo-friend' }, friend.el),
      h(
        'div',
        { class: 'duo-body' },
        app.lessons.length ? null : h('p', { class: 'lead', text: words.empty }),
        pathBlocks(path, drill ? null : next, start),
        moreBlock(path, start),
        h(
          'p',
          { class: 'home-links' },
          isDemo ? null : linkButton({ kind: 'secondary', size: 'small', href: '#add', text: words.add }),
          app.lessons.length ? h('a', { class: 'link', href: '#skills', text: words.skills }) : null,
        ),
      ),
    ),
  );
  friend.idle(true);
  return () => friend.destroy();
}
