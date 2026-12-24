// Step 3, Write: the plan becomes Python. Tests mark it; the friend steps in by itself when you are stuck.
//
// `w` is this step's state on the page. `revision` counts edits, so results of older code are dropped.

import { post } from './api.js';
import { code as codeWords, plan as planWords, write as words } from './strings-code.js';
import { h } from './dom.js';
import { MAX_CODE, over } from './limits.js';
import { button, setKind, working } from './parts.js';
import { big, problemLine } from './code-parts.js';
import { sentences } from './code-stage.js';
import { talkBox } from './code-talk.js';
import { showCode, showProbe, showPuzzle } from './code-help.js';
import { createEditor } from './editor.js';

const IDLE_MS = 75000; // sitting still this long with failing tests is a sign of being stuck too

/** Code that is too long for its line breaks after a bracket or a comma, not inside a value. */
const breakable = (code) => code.split(/(?<=[([{,])/).flatMap((part) => [part, h('wbr')]);

const pair = (term, value) => [h('dt', { text: term }), h('dd', {}, breakable(value))];

/** One test: its mark, its name, and what it runs, expects and got. Shared with the end page. */
export function testRow(test, result, { short = false } = {}) {
  const state = result ? (result.passed ? 'pass' : 'fail') : '';
  const label = result ? (result.passed ? words.passed : words.failed) : words.notRun;
  const mark = result ? (result.passed ? '✓' : '✗') : '';
  return h(
    'li',
    { class: `test ${state}` },
    h('span', { class: 'test-mark', role: 'img', 'aria-label': label, text: mark }),
    h('span', { class: 'test-name', text: test.name }),
    short
      ? null
      : h(
          'dl',
          { class: 'test-io' },
          test.call ? pair(words.runs, test.call) : null,
          test.stdin ? pair(words.typed, test.stdin.trimEnd()) : null,
          pair(words.should, test.expect.trimEnd()),
          result && !result.passed ? pair(words.printed, (result.got || words.nothing).trimEnd()) : null,
        ),
  );
}

// --- the plan beside the editor ------------------------------------------------------------------------------

function planChip(lines) {
  if (!lines) return null;
  if (!lines.length) return h('span', { class: 'plan-chip todo', text: words.notYet });
  const text = lines.length === 1 ? words.line(lines[0]) : words.lines(lines.join(', '));
  return h('span', { class: 'plan-chip done', text });
}

/** Each sentence of the plan with the lines of the code that do it; one that no line does yet is marked, and
 *  pointing at a sentence lights its lines beside the editor. Without `lines` it is just the plan. */
function drawPlan(w, lines = null) {
  w.plan.replaceChildren(
    ...sentences(w.desk.a.plan).map((text, i) => {
      const mine = lines ? lines[i] || [] : null;
      const on = () => mine && w.editor.light(mine);
      const off = () => w.editor.light([]);
      return h(
        'li',
        {
          class: mine === null ? '' : mine.length ? 'in-code' : 'not-yet',
          tabindex: mine?.length ? '0' : null,
          onmouseenter: on,
          onmouseleave: off,
          onfocus: on,
          onblur: off,
        },
        h('span', { class: 'plan-text', text }),
        planChip(mine),
      );
    }),
  );
}

/** Asks which lines do which sentence (a model maps them, code checks the numbers). */
async function matchPlan(w) {
  const { a } = w.desk;
  if (!a.plan || a.code.split('\n').length < 2) return;
  const mine = ++w.matching;
  const res = await post(`/code/${a.id}/match`, {});
  if (mine === w.matching && res.ok && res.data.lines) drawPlan(w, res.data.lines);
}

// --- the tests -----------------------------------------------------------------------------------------------

function drawTests(w) {
  const { a, place, setStatus } = w.desk;
  w.tests.replaceChildren(...a.tests.map((t, i) => testRow(t, a.results?.[i])));
  const n = a.tests.length;
  const failed = (a.results || []).filter((x) => !x.passed).length;
  if (!a.results) setStatus('todo', big(words.todo(n)));
  else if (a.all_passed) setStatus('pass', big(words.pass(n)));
  else setStatus('fail', big(words.fail(failed, n)));
  place.statusAct.replaceChildren(...(a.all_passed ? [w.next] : []));
  setKind(w.run, a.all_passed ? 'secondary' : 'primary'); // one button asks to be pressed: the next step's
}

function takeResults(w, results) {
  const { a } = w.desk;
  a.results = results;
  a.all_passed = results.length > 0 && results.every((x) => x.passed);
  drawTests(w);
  w.desk.header('write');
}

async function runTests(w) {
  const { desk, editor } = w;
  const code = editor.box.value;
  const extra = over(code, MAX_CODE);
  desk.fail(extra ? words.tooLong(extra) : '');
  if (extra || desk.inLine('run', w.run, () => runTests(w))) return;
  w.run.disabled = true;
  const restore = working(w.run, words.running);
  const submitted = w.revision;
  const res = await desk.ask('run', { code });
  restore();
  w.run.disabled = false;
  if (!editor.box.isConnected || submitted !== w.revision) return;
  if (!res.ok) {
    desk.fail(res.error, () => runTests(w));
    return;
  }
  desk.a.code = code;
  takeResults(w, res.data.results);
  const { all_passed: done, results } = desk.a;
  if (done) {
    editor.box.scrollTop = 0;
    w.help.hidden = true; // help for a failing test is done
  }
  if (res.data.help) took(w, res.data.help); // stuck twice in a row: the friend stepped in with more help
  matchPlan(w);
  // the face follows the tests: any test failing is a puzzled look, never a cheer; all passing is the cheer
  const failed = results.find((x) => !x.passed);
  const line = res.data.said || (failed ? words.goesWrong(failed.name) : '');
  desk.say(line, done ? 'warm' : 'confused', done ? 'cheer' : '');
  watchIdle(w);
}

// --- help ----------------------------------------------------------------------------------------------------

function took(w, entry) {
  w.desk.a.help.push(entry);
  if (entry.puzzle) {
    w.puzzle = entry.puzzle;
    showPuzzle(w.desk, w.help, entry.puzzle);
  }
  if (entry.code) showCode(w.help, entry.code);
  if (entry.probe) showProbe(w.desk, w.help, entry.probe);
  if (entry.trouble) w.desk.fail(entry.trouble);
}

/** Asks the friend for help. `idle` is the friend looking by itself: it may find nothing to say. Resolves to
 *  whether the message got through. */
async function askHelp(w, message, { again = null, idle = false } = {}) {
  const { desk, editor } = w;
  const { a, friend } = desk;
  desk.fail('');
  friend.setMood('thinking');
  const submitted = w.revision;
  const code = editor.box.value;
  const res = await desk.ask('help', { code, message, idle });
  if (!editor.box.isConnected) return true;
  const older = submitted !== w.revision; // the code changed meanwhile
  if (older && idle) return true; // back at work: the friend need not step in
  if (!res.ok) {
    friend.setMood('sorry');
    desk.fail(res.error, again);
    return false;
  }
  if (!older) {
    a.code = code;
    if (res.data.results) takeResults(w, res.data.results); // the code changed since the last run: tests ran again
  }
  if (idle && !res.data.text) {
    friend.setMood('listening');
    return true;
  }
  took(w, older ? { ...res.data, probe: null } : res.data); // a guess about a value belongs to the code it was asked of
  desk.say(res.data.text, 'curious');
  watchIdle(w);
  return true;
}

/** After a while of stillness the friend steps in, once per stretch. Typing or running starts the wait again;
 *  an edit hides the old results but a failed run still counts as needing help. */
function watchIdle(w) {
  const { desk } = w;
  clearTimeout(w.idle);
  if (desk.a.results) w.needsHelp = !desk.a.all_passed;
  if (!w.needsHelp) return;
  const mine = desk.act;
  w.idle = setTimeout(() => {
    if (mine === desk.act && !desk.busy && document.visibilityState === 'visible') askHelp(w, '', { idle: true });
  }, IDLE_MS);
}

// --- the step ------------------------------------------------------------------------------------------------

/** An edit makes every result, trace and question about the old code out of date. */
function edited(w) {
  const { desk } = w;
  const { a, friend, place } = desk;
  w.revision++;
  w.matching++;
  a.code = w.editor.box.value;
  if (a.results || a.probe || a.trace || a.session) {
    Object.assign(a, { results: null, probe: null, trace: null, session: null, all_passed: false });
    w.help.hidden = true;
    drawTests(w);
    drawPlan(w);
    w.editor.light([]);
    desk.header('write');
  }
  if (desk.busy || place.lineText.textContent) {
    desk.act++;
    friend.stop();
    friend.setMood('listening');
    place.lineText.textContent = '';
  }
  watchIdle(w);
}

function layWrite(desk) {
  const { a } = desk;
  const w = { desk, revision: 0, matching: 0, idle: 0, needsHelp: false };
  w.puzzle = [...a.help].reverse().find((x) => x.puzzle)?.puzzle || null;
  w.editor = createEditor(a.code, () => edited(w));
  w.tests = h('ol', { class: 'tests', 'aria-label': words.tests });
  w.plan = h('ol', { class: 'plan-lines' });
  w.help = h('div', { class: 'puzzle-box', hidden: true });
  w.next = button({ text: words.next, onclick: () => desk.open.trace() });
  w.run = button({ text: words.run, onclick: () => runTests(w) });
  w.again = button({
    kind: 'text',
    text: words.showPuzzle,
    hidden: !w.puzzle,
    onclick: () => w.puzzle && showPuzzle(desk, w.help, w.puzzle),
  });
  w.help.addEventListener('help-moved', () => {
    w.again.hidden = !w.help.hidden || !w.puzzle;
  });
  return w;
}

export function showWrite(desk) {
  const { a, friend, place } = desk;
  desk.header('write');
  desk.act++; // an answer for the step before is not drawn over this one
  place.side.className = 'code-side write-side';
  const w = layWrite(desk);
  drawPlan(w);
  drawTests(w);
  place.sideSlot.replaceChildren(talkBox(desk, words.ask, (message, again) => askHelp(w, message, { again })));
  place.work.className = 'code-work write';
  place.work.replaceChildren(
    h(
      'section',
      { class: 'panel problem-panel', 'aria-label': codeWords.problem },
      problemLine(a),
      a.plan ? [h('h2', { class: 'panel-title', text: planWords.yours }), w.plan] : null,
    ),
    h(
      'section',
      { class: 'panel editor-panel', 'aria-label': words.editor },
      h('div', { class: 'write-tools' }, w.run, w.again),
      w.editor.el,
      w.help,
    ),
    h('section', { class: 'panel tests-panel' }, h('h2', { class: 'panel-title', text: words.tests }), w.tests),
    place.side,
  );
  desk.showLine(a.results ? a.said || '' : a.plan ? a.write_start || '' : a.said || '');
  friend.stop();
  friend.setMood(!a.results ? 'listening' : a.all_passed ? 'gotit' : 'confused');
  if (a.probe) showProbe(desk, w.help, a.probe); // a question still waiting for its answer
  watchIdle(w);
  if (a.results) matchPlan(w);
}
