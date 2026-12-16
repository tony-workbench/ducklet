// A code lesson on one screen at #code/<id>, in the order a program is really made. Explain is the ordinary session.
//   Understand: work the first test by hand: what should it give, and how did you get it?
//   Plan:  say the plan in plain words. The friend acts it out word for word and runs it on the tests; the stage
//          shows what following your words did next to what it should do, and where the two part.
//   Write: turn the plan into Python. The friend steps in by itself when you are stuck, more while you stay stuck.
//   Trace: your own code runs step by step; the friend stops to ask what comes next, then shows what happened.

import { app, friendName, get, loadLessons, post, voice } from './api.js';
import { autoGrow, h, plural, reducedMotion, tidy, trouble, withCode } from './dom.js';
import { createFriend } from './friend.js';
import { createTrace } from './trace.js';

const STEPS = [['understand', 'Understand'], ['plan', 'Plan'], ['write', 'Write'], ['trace', 'Trace'], ['explain', 'Explain']];

/** Understand › Plan › Write › Trace › Explain. A step in `go` (key -> function) is a button, unless it is the current one. */
export function stepsStrip(current, done, go = {}) {
  const strip = h('ol', { class: 'code-steps', 'aria-label': 'Steps' });
  STEPS.forEach(([key, label], i) => {
    if (i) strip.append(h('li', { class: 'sep', 'aria-hidden': 'true', text: '›' }));
    const text = `${done.includes(key) ? '✓ ' : ''}${label}`;
    const open = key !== current && go[key];
    strip.append(h('li', { class: `code-step${done.includes(key) ? ' done' : ''}${open ? ' can-go' : ''}`, 'aria-current': key === current ? 'step' : null },
      open ? h('button', { type: 'button', class: 'step-go', text, onclick: go[key] }) : text));
  });
  return strip;
}

// Python's words, for the colours of the code panels. Plain text spans only: never HTML.
const KEYWORDS = new Set(('False None True and as assert async await break case class continue def del elif else except finally for '
  + 'from global if import in is lambda match nonlocal not or pass raise return try while with yield').split(' '));
const BUILTINS = new Set(('abs all any bool chr dict enumerate filter float input int isinstance iter len list map max min next '
  + 'object open ord print range repr reversed round set sorted str sum super tuple type zip').split(' '));
const TOKEN = /(#.*)|("""|''')|("(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_]\w*)|(\s+|.)/g;

/** Each line of a program as [kind, text] pieces: kw, str, num, com, fn, or '' for the rest. A triple-quoted
 *  string may run over several lines. A pure function. */
export function highlight(lines) {
  let open = '';  // the quotes of a triple-quoted string still open at the end of the line before
  return lines.map((line) => {
    const out = [];
    const push = (kind, text) => {
      const last = out[out.length - 1];
      if (last && last[0] === kind) last[1] += text;
      else out.push([kind, text]);
    };
    let at = 0;
    if (open) {
      const end = line.indexOf(open);
      if (end < 0) return line ? [['str', line]] : [];
      push('str', line.slice(0, end + 3));
      at = end + 3;
      open = '';
    }
    let word = '';  // the word before, so the name after def or class is coloured as a name
    TOKEN.lastIndex = at;
    while (at < line.length) {
      const m = TOKEN.exec(line);
      if (!m) break;
      const [text, comment, triple, str, num, name] = m;
      at = TOKEN.lastIndex;
      if (comment) push('com', text);
      else if (triple) {
        const end = line.indexOf(triple, at);
        if (end < 0) {
          push('str', line.slice(at - 3));
          open = triple;
          break;
        }
        push('str', line.slice(at - 3, end + 3));
        at = end + 3;
        TOKEN.lastIndex = at;
      } else if (str) push('str', text);
      else if (num) push('num', text);
      else if (name) {
        push(KEYWORDS.has(name) ? 'kw' : BUILTINS.has(name) || word === 'def' || word === 'class' ? 'fn' : '', text);
        word = name;
        continue;
      } else push('', text);
      if (text.trim()) word = '';
    }
    return out;
  });
}

/** The code as numbered, coloured lines; `light(n, kind)` lights one line. */
export function codePanel(code) {
  const pre = h('pre', { class: 'code', 'aria-label': 'Your code' },
    highlight(code.split('\n')).map((parts) => h('div', { class: 'code-line' }, h('span', { class: 'code-text' },
      parts.length ? parts.map(([kind, text]) => (kind ? h('span', { class: `tok-${kind}`, text }) : text)) : ' '))));
  let lit = null;
  return {
    el: pre,
    light(n, kind = 'lit') {
      for (const row of pre.querySelectorAll('.lit, .lit-next, .lit-error')) row.classList.remove('lit', 'lit-next', 'lit-error');
      lit = n ? pre.children[n - 1] : null;
      if (lit) {
        lit.classList.add(kind);
        lit.scrollIntoView({ block: 'nearest' });
      }
    },
  };
}

function testRow(t, r) {
  const state = r ? (r.passed ? 'pass' : 'fail') : '';
  return h('li', { class: `test ${state}` },
    h('span', { class: 'test-mark', role: 'img', 'aria-label': r ? (r.passed ? 'passed' : 'failed') : 'not run', text: r ? (r.passed ? '✓' : '✗') : '' }),
    h('span', { class: 'test-name', text: t.name }),
    h('dl', { class: 'test-io' },
      t.call ? [h('dt', { text: 'Runs' }), h('dd', { text: t.call })] : null,
      t.stdin ? [h('dt', { text: 'Typed in' }), h('dd', { text: t.stdin.trimEnd() })] : null,
      h('dt', { text: 'Should print' }), h('dd', { text: t.expect.trimEnd() }),
      r && !r.passed ? [h('dt', { text: 'Yours printed' }), h('dd', { text: (r.got || '(nothing)').trimEnd() })] : null));
}

/** A value short enough for a bead: long decimals to five significant digits ("47.2", "0.0047200…" -> "0.00472"). */
export function brief(v) {
  const s = String(v);
  if (/^-?\d*\.\d{5,}(e[-+]?\d+)?$/i.test(s) || /^-?\d+(\.\d+)?e[-+]?\d+$/i.test(s)) return String(Number(Number(s).toPrecision(5)));
  return s.length > 18 ? `${s.slice(0, 17)}…` : s;
}

/** The stage: what the friend did following the learner's words, next to what it should do. One lane per run,
 *  one row per variable, each value a bead that lights up in turn. The bead where the runs part is the one bright
 *  thing on the stage, with the learner's own words that made it hanging under it. `results` gives the tally. */
export function actStage(act, who, results = []) {
  const yours = act.yours || { vars: {} };
  const real = act.real || { vars: {} };
  const split = act.split || null;
  const names = [...new Set([...Object.keys(yours.vars), ...Object.keys(real.vars)])];
  const bead = (v, i, n, side) => {
    const off = split && split.name === n && i === split.at;
    const li = h('li', { class: `bead${off ? (side === 'yours' ? ' off' : ' on') : ''}${v === '…' ? ' more' : ''}`, title: v },
      h('span', { class: 'bead-v', text: brief(v) }));
    if (off && side === 'yours' && act.blame) li.append(h('span', { class: 'bead-tag', text: `“${act.blame}”` }));
    return li;
  };
  const lane = (label, run, side) => h('div', { class: `lane ${side}` },
    h('p', { class: 'lane-label', text: label }),
    names.filter((n) => run.vars[n]).map((n) => h('div', { class: 'lane-row' },
      h('code', { class: 'lane-name', text: n }),
      h('ol', { class: 'beads' }, run.vars[n].map((v, i) => bead(v, i, n, side))))));
  const same = !split && !yours.error && act.got === act.expect;
  const passed = results.filter((r) => r.passed).length;
  const tally = results.length ? h('p', { class: `stage-tally${passed === results.length ? ' all' : ''}`, 'aria-label': `${passed} of ${results.length} tests pass` },
    results.map((r) => h('span', { class: `dot${r.passed ? ' pass' : ''}`, title: r.name })),
    h('span', { class: 'tally-text', text: `${passed} of ${results.length} tests` })) : null;
  const outcome = h('div', { class: `stage-result ${yours.error ? 'stopped' : same ? 'same' : 'differs'}` },
    h('div', { class: 'res yours' }, h('span', { class: 'res-label', text: yours.error ? `${who} got stuck` : 'Your words gave' }),
      h('code', { class: 'res-v', text: yours.error ? 'error' : String(act.got).length <= 40 ? String(act.got) : brief(act.got) })),
    same ? null : h('div', { class: 'res real' }, h('span', { class: 'res-label', text: 'It should give' }),
      h('code', { class: 'res-v', text: act.expect })));
  const stage = h('div', { class: 'stage', role: 'group', 'aria-label': `${who} followed your words on ${act.call}` },
    h('div', { class: 'stage-top' }, h('p', { class: 'stage-call' }, h('code', { text: act.call })), tally),
    lane('Following your words', yours, 'yours'),
    Object.keys(real.vars).length ? lane('What it should do', real, 'real') : null,
    outcome);
  if (!reducedMotion()) {  // the beads light up one by one as the run goes; the bright one last
    [...stage.querySelectorAll('.bead')].forEach((b, i) => { b.style.animationDelay = `${Math.min(i, 24) * 80}ms`; b.classList.add('pop'); });
  }
  return stage;
}

/** The plan as a script, one sentence a line, the words that made the run go wrong marked. */
export function script(text, blame) {
  const lines = sentences(text);
  const want = String(blame || '').toLowerCase().replace(/[.!?]+$/, '').trim();
  const words = (t) => new Set(t.toLowerCase().match(/[a-z0-9]+/g) || []);
  let hit = want ? lines.findIndex((l) => l.toLowerCase().includes(want)) : -1;
  if (want && hit < 0) {  // not word for word: the sentence sharing the most words with it, two at least
    const w = words(want);
    const score = lines.map((l) => [...words(l)].filter((x) => w.has(x)).length);
    const best = Math.max(0, ...score);
    if (best >= 2) hit = score.indexOf(best);
  }
  return h('ol', { class: 'script' }, lines.map((l, i) => {
    if (i !== hit) return h('li', {}, h('span', { text: l }));
    const at = l.toLowerCase().indexOf(want);
    return h('li', { class: 'blamed' }, h('span', {}, at < 0 ? h('mark', { text: l })
      : [l.slice(0, at), h('mark', { text: l.slice(at, at + want.length) }), l.slice(at + want.length)]));
  }));
}

/** A plan as its sentences, for the list beside the editor. */
export function sentences(text) {
  return String(text || '').split(/(?<=[.!?])\s+|\n+/).map((t) => t.trim()).filter(Boolean);
}

export async function codeScreen(view, id, ctx) {
  const r = await get(`/code/${id}`);
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  let a = r.data;
  const who = friendName(a.friend);
  const friend = createFriend(a.friend);
  let busy = false;
  let act = 0;

  // the friend's line, in the session's speech style; an empty bubble is not shown (app.css)
  const lineText = h('p', { class: 'speech-text' });
  const speech = h('div', { class: 'speech', 'aria-live': 'polite' }, lineText);
  const heard = new Set();  // lines already said aloud on this page: a line on show is said once, never twice
  /** The friend's line on show; said aloud the first time it shows (a step's opening question, say). */
  function showLine(text) {
    lineText.textContent = text;
    if (text && !heard.has(text)) say(text, 'curious');
  }

  async function say(text, mood = 'curious', move = '') {
    if (text) heard.add(text);
    const my = ++act;
    // the line shows at once and stays while the reaction plays: the friend is never silent when it matters.
    // No new line keeps the last one rather than an empty bubble.
    if (text) lineText.textContent = text;
    friend.stop();  // a reaction still playing from before (a cheer) ends: the face follows this line
    friend.setMood(mood === 'warm' ? 'gotit' : mood);  // 'warm' is a way of speaking, not a pose
    if (move) {  // a reaction first: a cheer when every test passes, a surprised "oh" when a prediction was wrong
      await friend.play(move);
      if (my !== act) return;
    }
    if (!text) return;
    const blob = await voice(text, a.friend, mood);
    if (blob && my === act && speech.isConnected) await friend.say(blob, mood);
  }

  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const fail = (text) => { error.textContent = text; error.hidden = !text; };
  // one workspace: a header row (steps, title, the step's actions), then the step's columns. The friend's
  // panel is the right column of both steps: the friend, their line right under them, then what you answer.
  const head = h('header', { class: 'code-head' });
  // one big line under the header says the one thing that matters now: how the tests stand, the friend's
  // question, what really happened. The step's next button sits at its end.
  const statusMain = h('div', { class: 'status-main', 'aria-live': 'polite' });
  const statusAct = h('div', { class: 'status-act' });
  const status = h('div', { class: 'status-line' }, statusMain, statusAct);
  const big = (...kids) => h('p', { class: 'status-text' }, ...kids);
  function setStatus(kind, ...kids) {
    status.className = `status-line ${kind}`;
    statusMain.replaceChildren(...kids.filter(Boolean));
  }
  const work = h('div', { class: 'code-work' });
  const sideSlot = h('div', { class: 'side-slot' });
  const side = h('aside', { class: 'code-side', 'aria-label': who },
    h('div', { class: 'code-friend' }, friend.el), speech, sideSlot);
  const pageEl = h('div', { class: 'page code-page', 'data-friend': a.friend }, head, status, error, work);
  view.append(pageEl);
  function header(step) {
    // the Plan step is the theatre: the whole page goes dark and the friend stands in a spotlight
    pageEl.classList.toggle('theatre', step === 'plan');
    const done = [];
    if (a.understood) done.push('understand');
    if (a.plan_ok) done.push('plan');
    if (a.all_passed) done.push('write');
    if (a.session) done.push('trace');
    const go = { understand: () => showUnderstand() };
    if (a.understood) go.plan = () => showPlan();
    if (a.plan_ok || a.results) go.write = () => showWrite();
    if (a.all_passed) Object.assign(go, { trace: () => showTrace(), explain: () => startExplain() });
    head.replaceChildren(stepsStrip(step, done, go), h('h1', { text: a.title }));
  }

  // A box to talk to the friend: saying you are stuck makes them step in (the server decides how much).
  // `took` shows what came with the help: the puzzle, the example, a plan said plainly, the plan in Python.
  function talkBox(took, before = () => ({})) {
    const box = h('textarea', { class: 'say-box', rows: '1', placeholder: `Tell ${who} where you're stuck…`, 'aria-label': `Talk to ${who}` });
    const growBox = autoGrow(box);
    const sendBtn = h('button', { type: 'submit', class: 'btn quiet', text: 'Send' });
    async function send(message, idle = false) {
      if (busy) return null;
      busy = true; sendBtn.disabled = true; fail('');
      friend.setMood('thinking');
      const res = await post(`/code/${a.id}/help`, { code: a.code, message, idle, ...before() });
      busy = false; sendBtn.disabled = false;
      if (!res.ok) { friend.setMood('sorry'); fail(res.error); return null; }
      if (idle && !res.data.text) return null;
      if (message) { box.value = ''; growBox(); }
      a.help.push(res.data);
      took(res.data);
      say(res.data.text, 'curious');
      return res.data;
    }
    const form = h('form', { class: 'say', onsubmit: (e) => { e.preventDefault(); if (box.value.trim()) send(box.value.trim()); } }, box, sendBtn);
    box.addEventListener('keydown', (e) => {  // Enter sends; Shift+Enter is a new line
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });
    return { form, send };
  }

  // The problem in one line, its first sentence, that opens to the whole of it. Understand shows it in full;
  // Plan and Write need it only to look back at.
  function problemLine() {
    const first = String(a.problem || '').split(/(?<=[.!?])\s+/)[0] || '';
    return h('details', { class: 'problem-mini' },
      h('summary', {}, h('span', { class: 'problem-label', text: 'Problem' }), h('span', { class: 'problem-first', text: first })),
      h('p', { class: 'problem-text', text: a.problem }));
  }

  // --- understand --------------------------------------------------------------------------------------------
  function showUnderstand() {
    header('understand');
    act++;
    side.className = 'code-side';
    const call = a.hand || '';
    const value = h('input', { class: 'hand-input big', type: 'text', placeholder: '?', 'aria-label': `What ${call || 'it'} should give`, autocomplete: 'off' });
    // the answer box grows with what is typed (code.css caps it at the row), so a long answer is never cut off
    const fit = () => { value.style.width = `${Math.max(3, value.value.length + 2)}ch`; };
    value.addEventListener('input', fit);
    // a sum as the example only when the answer is a number; otherwise a neutral one
    const handTest = a.tests.find((t) => (t.call && call && call.includes(t.call.replace(/^print\((.*)\)$/s, '$1').trim()))
      || (t.stdin && call === `typing "${t.stdin.trim()}"`)) || a.tests[0];
    const numeric = /^-?\d+(\.\d+)?$/.test(String(handTest?.expect || '').trim());
    const how = h('textarea', { id: 'hand-how', class: 'hand-input', rows: '2', placeholder: numeric ? 'For example: 4 + 7 + 2' : 'First…, then…' });
    const go = h('button', { type: 'submit', class: 'btn', text: 'Check' });
    const next = h('button', { type: 'button', class: 'btn', text: 'Next: say your plan', onclick: () => showPlan() });
    const result = h('div', { class: 'hand-result', 'aria-live': 'polite' });
    const answered = (good, text) => {
      result.className = `hand-result ${good ? 'pass' : 'fail'}`;
      result.replaceChildren(h('p', { text }), ...(a.understood ? [next] : []));
    };
    setStatus('');
    statusAct.replaceChildren();
    if (a.understood) answered(true, 'You worked it out.');
    const form = h('form', { class: 'work-by-hand', onsubmit: async (e) => {
      e.preventDefault();
      if (!value.value.trim() || busy) return;
      busy = true; go.disabled = true; fail('');
      const res = await post(`/code/${a.id}/understand`, { said: value.value.trim(), how: how.value.trim() });
      busy = false; go.disabled = false;
      if (!res.ok) return fail(res.error);
      const m = res.data;
      a.said = m.said;
      if (m.done) {
        a.understood = true;
        a.step = 'plan';
        header('understand');
        const end = (v) => (/[.!?…]$/.test(String(v).trim()) ? v : `${v}.`);  // no second full stop after "Ada!"
        answered(m.mark === 'right', m.mark === 'right' ? `Yes, ${end(m.expect)}` : `It gives ${end(m.expect)}`);
        next.focus({ preventScroll: true });
      } else answered(false, `Not ${value.value.trim()}.`);
      say(m.said, m.mark === 'right' ? 'warm' : 'curious', m.mark === 'right' ? 'gotit' : '');
    } },
    h('div', { class: 'equation' }, call ? h('code', { class: 'eq-call', text: call }) : null, h('span', { class: 'eq-answer' }, h('span', { class: 'eq-sign', 'aria-hidden': 'true', text: '=' }), value)),
    h('label', { class: 'field-label', for: how.id, text: 'How you got it' }), how, h('div', { class: 'actions' }, go), result);
    sideSlot.replaceChildren();
    work.className = 'code-work understand';
    work.replaceChildren(
      h('section', { class: 'panel problem-card', 'aria-label': 'Problem' },
        h('h2', { class: 'ask-title', text: 'Work it out by hand' }),
        h('p', { class: 'problem-text', text: a.problem }), form),
      side);
    // the friend asks it in their own words; the card's title only names the task
    showLine(a.said || a.ask || '');
    value.focus({ preventScroll: true });
  }

  // --- plan ----------------------------------------------------------------------------------------------------
  function showPlan() {
    header('plan');
    act++;
    side.className = 'code-side plan-side';
    const words = h('textarea', { class: 'plan-box', rows: '6', 'aria-label': 'Your plan',
      placeholder: 'Say it the way you would tell a friend. First…, then…, and at the end…' });
    words.value = a.plan || '';
    const actBtn = h('button', { type: 'submit', class: 'btn', text: `Act it out, ${who}` });
    const writeBtn = h('button', { type: 'button', class: 'btn', text: 'Next: write it in Python', onclick: () => showWrite() });
    const stageSlot = h('div', { class: 'stage-slot' });
    const cards = h('div', { class: 'help-cards' });
    // once acted out, the plan reads as a script with the words that went wrong marked; Change opens it again
    const scriptSlot = h('div', { class: 'script-slot' });
    const editBtn = h('button', { type: 'button', class: 'btn quiet small', text: 'Change the plan', onclick: () => editing(true) });
    function editing(on) {
      form.hidden = !on;
      scriptSlot.hidden = on;
      if (on) words.focus({ preventScroll: true });
    }
    function drawScript() {
      scriptSlot.replaceChildren(script(a.plan, a.plan_ok ? '' : a.act?.blame), editBtn);
    }
    // the one big line: how the friend's run went, in the Write step's words; the next step sits at its end
    function planStatus() {
      statusAct.replaceChildren(...(a.plan_ok && !busy ? [writeBtn] : []));
      const res = a.plan_results || [];
      const n = res.length;
      const wrong = res.filter((r) => !r.passed).length;
      if (busy || !a.plan) setStatus('');
      else if (a.act && n && !wrong) setStatus('pass', big(`✓ ${who}'s run passes ${n === 1 ? 'the test' : n === 2 ? 'both tests' : `all ${n} tests`}`));
      else if (a.act && n) setStatus('fail', big(`✗ ${who}'s run: ${wrong} of ${n} ${n === 1 ? 'test' : 'tests'} ${wrong === 1 ? 'goes' : 'go'} wrong`));
      else if (a.plan_ok) setStatus('pass', big('✓ Your plan is ready'));
      else if (a.act) setStatus('fail', big(`✗ ${who}'s run went wrong`));
      else setStatus('fail', big(`✗ ${who} could not follow that one`), h('p', { class: 'status-sub', text: 'Say it as steps: first…, then…' }));
    }
    // the stage is there only while the friend acts it out and when there is a run to show; otherwise it folds
    // away and the plan box is the page (code.css hides an empty stage panel)
    function drawStage(results = a.plan_results) {
      if (busy) {
        stageSlot.replaceChildren(h('div', { class: 'stage empty' }, h('p', { class: 'stage-hint', text: `${who} is acting it out` }),
          h('span', { class: 'acting-dots', 'aria-hidden': 'true' }, h('i'), h('i'), h('i'))));
      } else stageSlot.replaceChildren(...(a.act ? [actStage(a.act, who, results || [])] : []));
      planStatus();
    }
    function took(entry) {
      if (entry.told) cards.replaceChildren(h('aside', { class: 'card-help told' },
        h('p', { class: 'hint-title', text: 'One plan that works' }), h('ol', {}, entry.told.map((t) => h('li', { text: t }))),
        h('p', { class: 'hint-note', text: 'Now say it your own way, and let them act it out.' })));
      if (entry.step === 3 && a.example === null) refreshExample();
    }
    async function refreshExample() {
      const r = await get(`/code/${a.id}`);
      if (r.ok && r.data.example) { a.example = r.data.example; drawExample(); }
    }
    function drawExample() {
      const ex = a.example;
      if (!ex) return;
      const lines = ex.code.split('\n');
      cards.prepend(h('aside', { class: 'card-help example' },
        h('p', { class: 'hint-title', text: 'A worked example of the same kind' }),
        h('p', { class: 'example-problem', text: ex.problem }),
        h('ol', { class: 'example-steps' }, ex.steps.map((st) => h('li', {},
          h('span', { class: 'step-label', text: st.label }),
          h('code', { class: 'step-code', text: lines.slice(st.lines[0] - 1, st.lines[1]).map((l) => l.trim()).join('  ') })))),
        h('p', { class: 'example-run' }, h('code', { text: ex.call.replace(/^print\((.*)\)$/, '$1') }), ' gives ', h('code', { text: ex.output }))));
    }
    const talk = talkBox(took);
    const form = h('form', { class: 'plan-form', onsubmit: async (e) => {
      e.preventDefault();
      if (!words.value.trim() || busy) return;
      busy = true; actBtn.disabled = true; fail('');
      friend.setMood('thinking');
      stageSlot.classList.add('acting');
      drawStage();
      const res = await post(`/code/${a.id}/plan`, { plan: words.value.trim() });
      busy = false; actBtn.disabled = false;
      stageSlot.classList.remove('acting');
      if (!res.ok) { friend.setMood('sorry'); drawStage(); return fail(res.error); }
      const m = res.data;
      a.plan = words.value.trim(); a.act = m.act; a.plan_ok = m.done; a.plan_results = m.results; a.said = m.said;
      drawStage(m.results);
      const allPass = (m.results || []).length > 0 && m.results.every((r) => r.passed);
      if (m.done) { a.step = 'write'; header('plan'); }
      planStatus();
      drawScript();
      editing(!a.act && !m.done);  // nothing acted out: the words stay open to say again
      if (m.done) writeBtn.focus({ preventScroll: true });
      if (m.help) { a.help.push(m.help); took(m.help); }
      // the face follows the run: a run that goes wrong is a puzzled look, never a laugh
      say(m.said, m.done || allPass ? 'warm' : a.act ? 'confused' : 'curious', m.done ? 'cheer' : '');
    } }, words, h('div', { class: 'actions' }, actBtn));
    sideSlot.replaceChildren(talk.form);
    work.className = 'code-work plan';
    work.replaceChildren(
      h('section', { class: 'panel plan-panel', 'aria-label': 'Plan' },
        h('h2', { class: 'ask-title', text: 'How would you get there, step by step?' }),
        problemLine(),
        scriptSlot, form),
      h('section', { class: 'panel stage-panel', 'aria-label': `What ${who} did` }, stageSlot, cards),
      side);
    drawStage();
    drawExample();
    const told = [...a.help].reverse().find((x) => x.told);
    if (told) took(told);
    drawScript();
    editing(!a.act);
    showLine(a.act ? a.said || '' : '');
    // the face follows the run on screen: no laugh left over from the step before
    const ran = a.plan_results || [];
    friend.stop();
    friend.setMood(!a.act ? 'listening' : ran.length && ran.every((r) => r.passed) ? 'gotit' : 'confused');
  }

  // --- write -----------------------------------------------------------------------------------------------
  function showWrite() {
    header('write');
    side.className = 'code-side write-side';
    let revision = 0;
    const editor = h('textarea', { class: 'editor', spellcheck: 'false', autocapitalize: 'off', autocomplete: 'off',
      'aria-label': 'Your code', rows: '14', wrap: 'off' });
    editor.value = a.code;
    editor.addEventListener('keydown', (e) => {  // Tab indents, as in an editor
      if (e.key !== 'Tab' || e.shiftKey) return;
      e.preventDefault();
      editor.setRangeText('    ', editor.selectionStart, editor.selectionEnd, 'end');
      editor.dispatchEvent(new Event('input', { bubbles: true }));
    });
    // line numbers beside the editor, kept in step with its lines and its scrolling
    const gutter = h('div', { class: 'editor-gutter', 'aria-hidden': 'true' });
    function numberLines() {
      const n = Math.max(1, editor.value.split('\n').length);
      if (gutter.childElementCount !== n) gutter.replaceChildren(...Array.from({ length: n }, (_, i) => h('span', { text: String(i + 1) })));
      gutter.scrollTop = editor.scrollTop;
    }
    editor.addEventListener('input', numberLines);
    editor.addEventListener('scroll', () => { gutter.scrollTop = editor.scrollTop; });
    numberLines();

    const tests = h('ol', { class: 'tests', 'aria-label': 'Tests' });
    const nextBtn = h('button', { type: 'button', class: 'btn', text: 'Trace it step by step', onclick: () => showTrace() });

    // Each sentence of the plan with the lines of the code that do it (POST /match, a model maps, code checks the
    // numbers); a sentence no line does yet is marked, and pressing a sentence lights its lines beside the editor.
    const planList = h('ol', { class: 'plan-lines' });
    const lightLines = (lines) => [...gutter.children].forEach((s, i) => s.classList.toggle('lit', lines.includes(i + 1)));
    function drawPlan(lines = null) {
      planList.replaceChildren(...sentences(a.plan).map((text, i) => {
        const mine = lines ? lines[i] || [] : null;
        const chip = mine == null ? null : mine.length
          ? h('span', { class: 'plan-chip done', text: mine.length === 1 ? `line ${mine[0]}` : `lines ${mine.join(', ')}` })
          : h('span', { class: 'plan-chip todo', text: 'not in your code yet' });
        return h('li', { class: mine == null ? '' : mine.length ? 'in-code' : 'not-yet', tabindex: mine?.length ? '0' : null,
          onmouseenter: () => mine && lightLines(mine), onmouseleave: () => lightLines([]),
          onfocus: () => mine && lightLines(mine), onblur: () => lightLines([]) }, h('span', { class: 'plan-text', text }), chip);
      }));
    }
    let matching = 0;
    async function matchPlan() {
      if (!a.plan || a.code.split('\n').length < 2) return;
      const mine = ++matching;
      const res = await post(`/code/${a.id}/match`, {});
      if (mine === matching && res.ok && res.data.lines) drawPlan(res.data.lines);
    }
    drawPlan();
    const drawTests = () => {
      tests.replaceChildren(...a.tests.map((t, i) => testRow(t, a.results?.[i])));
      const n = a.tests.length;
      const failed = (a.results || []).filter((x) => !x.passed).length;
      if (!a.results) setStatus('todo', big(n === 1 ? 'Make the test pass' : n === 2 ? 'Make both tests pass' : `Make all ${n} tests pass`));
      else if (a.all_passed) setStatus('pass', big(n === 1 ? '✓ The test passes' : `✓ All ${n} tests pass`));
      else setStatus('fail', big(`✗ ${failed} of ${n} ${n === 1 ? 'test fails' : 'tests fail'}`));
      statusAct.replaceChildren(...(a.all_passed ? [nextBtn] : []));
    };
    drawTests();
    const helpBox = h('div', { class: 'puzzle-box', hidden: true });

    const runBtn = h('button', { type: 'button', class: `btn${a.all_passed ? ' quiet' : ''}`, text: 'Run the tests', onclick: async () => {
      if (busy) return;
      busy = true; runBtn.disabled = true; fail('');
      const submitted = revision;
      const res = await post(`/code/${a.id}/run`, { code: editor.value });
      busy = false; runBtn.disabled = false;
      if (!editor.isConnected || submitted !== revision) return;
      if (!res.ok) return fail(res.error);
      a.code = editor.value;
      a.results = res.data.results;
      a.all_passed = a.results.length > 0 && a.results.every((x) => x.passed);
      drawTests();
      runBtn.classList.toggle('quiet', a.all_passed);
      if (a.all_passed) { editor.scrollTop = 0; helpBox.hidden = true; }  // help for a failing test is done
      header('write');
      if (res.data.help) took(res.data.help);  // stuck twice in a row: the friend stepped in with more help
      matchPlan();
      // the face follows the tests: any test failing is a puzzled look, never a cheer; all passing is the cheer
      const firstFail = a.results.find((x) => !x.passed);
      const line = res.data.said || (firstFail ? `Hmm, "${firstFail.name}" goes wrong. What does your code do there?` : '');
      say(line, a.all_passed ? 'warm' : 'confused', a.all_passed ? 'cheer' : '');
      watchIdle();
    } });

    // Sitting still with failing tests is a sign of being stuck too: after a while the friend steps in by itself,
    // once per stretch of stillness. Typing or running starts the wait again.
    const IDLE_MS = 75000;
    let idleTimer = 0;
    // Edits hide stale results, but a failed run should still allow an idle hint.
    let needsHelp = false;
    function watchIdle() {
      clearTimeout(idleTimer);
      if (a.results) needsHelp = !a.all_passed;
      if (!needsHelp) return;
      const mine = act;
      idleTimer = setTimeout(() => { if (mine === act && !busy && document.visibilityState === 'visible') help('', true); }, IDLE_MS);
    }
    editor.addEventListener('input', () => {
      revision++;
      matching++;
      a.code = editor.value;
      if (a.results || a.probe || a.trace || a.session) {
        a.results = a.probe = a.trace = a.session = null;
        a.all_passed = false;
        helpBox.hidden = true;
        drawTests();
        drawPlan();
        lightLines([]);
        runBtn.classList.remove('quiet');
        header('write');
      }
      if (busy || lineText.textContent) {
        act++;
        friend.stop();
        friend.setMood('listening');
        lineText.textContent = '';
      }
      watchIdle();
    });
    const box = h('textarea', { class: 'say-box', rows: '1', placeholder: `Ask ${who}…`, 'aria-label': `Talk to ${who}` });
    const growBox = autoGrow(box);
    const sendBtn = h('button', { type: 'submit', class: 'btn quiet', text: 'Send' });
    const form = h('form', { class: 'say', onsubmit: (e) => { e.preventDefault(); if (box.value.trim()) help(box.value.trim()); } }, box, sendBtn);
    box.addEventListener('keydown', (e) => {  // Enter sends, as in the talk with the friend; Shift+Enter is a new line
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });

    function took(entry) {
      a.help.push(entry);
      if (entry.puzzle) { lastPuzzle = entry.puzzle; showPuzzle(helpBox, entry.puzzle); }
      if (entry.code) showCode(helpBox, entry.code);
      if (entry.probe) showProbe(helpBox, entry.probe);
    }
    // Predict, then run: what will this variable be? The answer is marked by code against what the code really does.
    function showProbe(box, p) {
      const input = h('input', { class: 'hand-input probe-input', type: 'text', placeholder: '?', autocomplete: 'off', 'aria-label': `What ${p.name} will be` });
      const go = h('button', { type: 'submit', class: 'btn', text: 'Check' });
      const out = h('div', { class: 'probe-result', 'aria-live': 'polite' });
      const form = h('form', { class: 'probe', onsubmit: async (e) => {
        e.preventDefault();
        if (!input.value.trim() || busy) return;
        busy = true; go.disabled = true;
        const res = await post(`/code/${a.id}/probe`, { said: input.value.trim() });
        busy = false; go.disabled = false;
        if (!res.ok) return fail(res.error);
        input.disabled = true; go.hidden = true;
        out.className = `probe-result ${res.data.mark === 'right' ? 'pass' : 'fail'}`;
        out.replaceChildren(
          h('p', {}, h('span', { class: 'probe-k', text: 'Your code makes it' }), h('code', { class: 'probe-v', text: res.data.real })),
          h('p', {}, h('span', { class: 'probe-k', text: 'Your plan needs' }), h('code', { class: 'probe-v plan', text: res.data.plan })));
        say(res.data.said, 'curious');
      } },
      h('p', { class: 'probe-ask' }, 'With ', h('code', { text: p.call }), ', what is ', h('code', { text: p.name }),
        p.at ? ` the ${p.nth} time it changes?` : ' at the start?'),
      h('div', { class: 'probe-row' }, input, go), out);
      box.replaceChildren(h('div', { class: 'hint-head' }, h('span', { class: 'hint-title', text: 'Guess, then see' }),
        h('button', { type: 'button', class: 'link hint-close', text: 'Close', onclick: () => { box.hidden = true; } })), form);
      box.hidden = false;
      input.focus();
    }
    async function help(message, idle = false) {
      if (busy) return;
      busy = true; sendBtn.disabled = true; fail('');
      friend.setMood('thinking');
      const submitted = revision;
      const res = await post(`/code/${a.id}/help`, { code: editor.value, message, idle });
      busy = false; sendBtn.disabled = false;
      if (!editor.isConnected || submitted !== revision) return;
      if (!res.ok) { friend.setMood('sorry'); return fail(res.error); }
      if (message && box.value.trim() === message) { box.value = ''; growBox(); }
      const entry = res.data;
      a.code = editor.value;
      if (entry.results) {  // the code changed since the last run: the server ran the tests again
        a.results = entry.results;
        a.all_passed = a.results.length > 0 && a.results.every((x) => x.passed);
        drawTests();
        runBtn.classList.toggle('quiet', a.all_passed);
        header('write');
      }
      if (idle && !entry.text) { friend.setMood('listening'); return; }
      took(entry);
      say(entry.text, 'curious');
      watchIdle();
    }
    let lastPuzzle = [...a.help].reverse().find((x) => x.puzzle)?.puzzle || null;
    const puzzleBtn = h('button', { type: 'button', class: 'btn ghost', text: 'Show the puzzle', hidden: !lastPuzzle,
      onclick: () => { if (lastPuzzle) showPuzzle(helpBox, lastPuzzle); } });
    helpBox.addEventListener('puzzle-shown', () => { puzzleBtn.hidden = !helpBox.hidden || !lastPuzzle; });

    sideSlot.replaceChildren(form);
    work.className = 'code-work write';
    work.replaceChildren(
      h('section', { class: 'panel problem-panel', 'aria-label': 'Problem' },
        problemLine(),
        a.plan ? [h('h2', { class: 'panel-title', text: 'Your plan' }), planList] : null),
      h('section', { class: 'panel editor-panel', 'aria-label': 'Editor' },
        h('div', { class: 'write-tools' }, runBtn, puzzleBtn),
        h('div', { class: 'editor-wrap' }, gutter, editor),
        helpBox),
      h('section', { class: 'panel tests-panel' },
        h('h2', { class: 'panel-title', text: 'Tests' }),
        tests),
      side);
    showLine(a.results ? a.said || '' : a.plan ? a.write_start || '' : a.said || '');
    friend.stop();
    friend.setMood(!a.results ? 'listening' : a.all_passed ? 'gotit' : 'confused');
    if (a.probe) showProbe(helpBox, a.probe);  // a question still waiting for its answer
    watchIdle();
    if (a.results) matchPlan();
  }

  // the last level of help while writing: their own plan in Python, to read next to their sentences
  function showCode(box, code) {
    box.replaceChildren(h('div', { class: 'hint-head' }, h('span', { class: 'hint-title', text: 'Your plan in Python' }),
      h('button', { type: 'button', class: 'link hint-close', text: 'Close', onclick: () => { box.hidden = true; } })),
    codePanel(code).el, h('p', { class: 'hint-note', text: 'Read it next to your plan, then type it your way. After this one you will do one more like it, on your own.' }));
    box.hidden = false;
  }

  function showPuzzle(box, pieces) {
    let order = pieces.map((p) => p.key);
    const byKey = Object.fromEntries(pieces.map((p) => [p.key, p]));
    const list = h('ol', { class: 'parsons', 'aria-label': 'Lines to put in order' });
    const note = h('p', { class: 'hint-note', 'aria-live': 'polite' });
    let dragging = null;
    const draw = (right = []) => list.replaceChildren(...order.map((k, n) => h('li', {
      class: `parsons-line${right.includes(k) ? ' right' : ''}`, draggable: 'true', style: `padding-left:${12 + byKey[k].indent * 24}px`,
      ondragstart: () => { dragging = k; }, ondragover: (e) => e.preventDefault(),
      ondrop: (e) => { e.preventDefault(); if (!dragging || dragging === k) return; order = order.filter((x) => x !== dragging); order.splice(order.indexOf(k) + (n > order.indexOf(k) ? 1 : 0), 0, dragging); dragging = null; draw(); },
    }, h('span', { class: 'parsons-text', text: byKey[k].text }),
      h('span', { class: 'parsons-move' },
        h('button', { type: 'button', class: 'link', 'aria-label': 'Move up', text: '↑', disabled: n === 0, onclick: () => { [order[n - 1], order[n]] = [order[n], order[n - 1]]; draw(); } }),
        h('button', { type: 'button', class: 'link', 'aria-label': 'Move down', text: '↓', disabled: n === order.length - 1, onclick: () => { [order[n + 1], order[n]] = [order[n], order[n + 1]]; draw(); } })))));
    draw();
    const check = h('button', { type: 'button', class: 'btn small', text: 'Check the order', onclick: async () => {
      const res = await post(`/code/${a.id}/puzzle`, { order });
      if (!res.ok) return fail(res.error);
      draw(res.data.right);
      note.textContent = res.data.done ? 'All in order. Now fill the blanks in your own code.' : `${res.data.right.length} of ${order.length} lines are in place.`;
    } });
    box.replaceChildren(h('div', { class: 'hint-head' }, h('span', { class: 'hint-title', text: 'Puzzle: put the lines in order, then fill each ____' }),
      h('button', { type: 'button', class: 'link hint-close', text: 'Close', onclick: () => { box.hidden = true; box.dispatchEvent(new Event('puzzle-shown')); } })),
    list, h('div', { class: 'puzzle-foot' }, check, note));
    box.hidden = false;
    box.dispatchEvent(new Event('puzzle-shown'));
  }

  // --- trace -----------------------------------------------------------------------------------------------
  async function showTrace(test = 0) {
    // shown once every question was answered or the run was followed to its end: then it is the one next thing
    const explain = h('button', { type: 'button', class: 'btn', text: `Tell ${who} why it works`, onclick: () => startExplain() });
    header('trace');
    statusAct.replaceChildren();
    setStatus('todo', big('Press Next step and watch it run'));
    const traceTurn = ++act;  // the write step's line and voice end here
    lineText.textContent = '';
    side.className = 'code-side trace-side';
    friend.setMood('thinking');
    const res = await post(`/code/${a.id}/trace`, { test });
    if (act !== traceTurn) return;
    if (!res.ok) { setStatus('fail', big('This run could not be traced')); return fail(res.error); }
    const data = res.data;
    const panel = codePanel(a.code);
    const stage = h('div', { class: 'trace-holder' });
    const stops = data.stops;
    const answered = new Set();
    let pending = null;
    let seen = false;
    const t = createTrace(stage, data, { onShow: (i, s) => panel.light(s.line, s.event === 'error' ? 'lit-error' : 'lit') });
    const back = h('button', { type: 'button', class: 'btn quiet small', text: '← Back', onclick: () => move(-1) });
    const fwd = h('button', { type: 'button', class: 'btn small', text: 'Next step →', onclick: () => move(1) });
    // a question still unanswered ahead comes first: Jump goes to it, never past it, so Explain is earned
    const nextStop = () => stops.map((s, n) => ({ s, n })).filter(({ s, n }) => !answered.has(n) && s.at > t.step)
      .sort((x, y) => x.s.at - y.s.at)[0] || null;
    const toEnd = h('button', { type: 'button', class: 'link', text: 'Jump to the end', onclick: () => {
      if (pending !== null) return;
      const ahead = nextStop();
      if (ahead) { t.show(ahead.s.at); ask(ahead.n); } else { t.show(t.count - 1); atEnd(); }
      drawButtons();
    } });
    const picker = h('select', { class: 'trace-test', id: 'trace-test', onchange: () => showTrace(Number(picker.value)) },
      a.tests.map((x, n) => h('option', { value: String(n), selected: x.name === data.test.name, text: x.name })));

    // one primary at a time: "Show me" while a question is open, else "Next step"; "Explain" once it is all seen
    function drawButtons() {
      fwd.disabled = t.step >= t.count - 1 || pending !== null;
      back.disabled = t.step <= 0;
      fwd.classList.toggle('quiet', pending !== null || fwd.disabled);
      toEnd.textContent = nextStop() ? 'Jump to the next question' : 'Jump to the end';
      toEnd.hidden = pending !== null || t.step >= t.count - 1;
      // seen: every question answered, or the run followed to its end; it stays seen when you step back
      seen = seen || (t.count > 0 && ((stops.length > 0 && answered.size >= stops.length) || t.step >= t.count - 1));
      statusAct.replaceChildren(...(seen && pending === null ? [explain] : []));
    }

    // the last step: the whole run, or what stopped it (an error, or too many steps to show)
    function atEnd() {
      const last = data.steps[data.steps.length - 1];
      if (data.stopped) setStatus('fail', big('It ran too long to show every step'));
      else if (last?.event === 'error') setStatus('fail', big('✗ It stopped with an error'), data.error ? h('p', { class: 'status-sub', text: data.error }) : null);
      else setStatus('pass', big('✓ That is the whole run'));
    }

    function move(dir) {
      if (pending !== null && dir > 0) return;
      const next = t.step + dir;
      const stop = stops.findIndex((s, n) => s.at === next && !answered.has(n));
      t.show(next);
      if (stop >= 0 && dir > 0) ask(stop);
      else if (dir > 0 && next >= t.count - 1) atEnd();
      else if (dir < 0 && !status.classList.contains('ask')) setStatus('todo', big('Press Next step and watch it run'));
      drawButtons();
    }

    // the friend's question is the big line at the top: while it waits the speech bubble steps aside, so the
    // question is never on the screen twice
    function ask(n) {
      pending = n;
      fwd.disabled = true;
      side.classList.add('awaiting');
      const input = h('textarea', { class: 'say-box', rows: '1', placeholder: 'What do you think?', 'aria-label': 'Your prediction' });
      autoGrow(input, 120);
      const go = h('button', { type: 'submit', class: 'btn', text: 'Show me' });
      setStatus('ask', h('p', { class: 'status-label', text: `${who} asks` }), big(...withCode(stops[n].ask, stops[n].name)),
        h('form', { class: 'say', onsubmit: async (e) => {
          e.preventDefault();
          if (!input.value.trim()) return;
          go.disabled = true;
          const my = act;
          const marked = await post(`/code/${a.id}/predict`, { run: data.run, stop: n, said: input.value.trim() });
          if (my !== act) return;  // another test was picked meanwhile: this answer no longer belongs on screen
          if (!marked.ok) { go.disabled = false; return fail(marked.error); }
          answered.add(n);
          pending = null;
          t.show(stops[n].reveal);
          const m = marked.data;
          setStatus(`reveal ${m.mark}`, big(h('span', { class: 'mark', text: m.mark === 'right' ? '✓' : m.mark === 'wrong' ? '✗' : '?' }),
            m.kind === 'error' ? 'It stopped with ' : m.kind === 'print' ? 'It printed ' : `${m.name || 'It'} ${m.kind === 'return' ? 'returned' : 'became'} `,
            h('code', { text: m.answer })),
            h('p', { class: 'status-sub', text: `You said: ${m.prediction ?? input.value.trim()}` }));
          side.classList.remove('awaiting');
          drawButtons();
          (statusAct.firstElementChild || fwd).focus({ preventScroll: true });  // the form is gone: focus the next thing
          say(m.said, m.mark === 'right' ? 'warm' : m.mark === 'wrong' ? 'confused' : 'curious',
            m.mark === 'right' ? 'cheer' : m.mark === 'wrong' ? 'oops' : '');
        } }, input, go));
      say(stops[n].ask, 'curious');
      input.focus({ preventScroll: true });
    }

    side.classList.remove('awaiting');
    sideSlot.replaceChildren();
    work.className = 'code-work trace trace-view';
    work.replaceChildren(
      h('section', { class: 'panel trace-code', 'aria-label': 'Your code' },
        h('div', { class: 'panel-bar' }, h('label', { class: 'panel-title', for: picker.id, text: 'Test' }), picker),
        panel.el,
        h('div', { class: 'trace-nav' }, back, fwd, toEnd)),
      h('section', { class: 'trace-stage', 'aria-label': 'What the program holds' }, stage),
      side);
    t.show(0);
    if (stops.some((s) => s.at === 0)) ask(stops.findIndex((s) => s.at === 0));
    drawButtons();
    if (!data.steps.length) { setStatus('fail', big(data.error || 'There is nothing to step through')); friend.setMood('confused'); }
    else if (t.count === 1 && pending === null) atEnd();  // a one-step run is already at its end
  }

  async function startExplain() {
    if (busy) return;
    busy = true;
    friend.setMood('thinking');
    const res = await post(`/code/${a.id}/explain`, { friend: app.friend });
    busy = false;
    if (!res.ok) { friend.setMood('sorry'); return fail(res.error); }
    app.started.add(res.data.session);
    ctx.go(`session/${res.data.session}`);
  }

  if (a.step === 'trace' && a.all_passed && a.trace) await showTrace();
  else if (a.step === 'understand') showUnderstand();
  else if (a.step === 'plan') showPlan();
  else showWrite();
  friend.idle(true);
  friend.warm(['cheer', 'oops', 'gotit']);
  return () => { act++; friend.destroy(); };
}

// --- add your own code -------------------------------------------------------------------------------------
export async function addCodeScreen(view, _arg, ctx) {
  const who = friendName(app.friend);
  const title = h('input', { class: 'field', type: 'text', maxlength: '80', placeholder: 'For example: Count vowels', 'aria-label': 'Name' });
  const problem = h('textarea', { class: 'field', rows: '4', placeholder: 'What should the program do? Say it the way the homework does.', 'aria-label': 'What it should do' });
  const code = h('textarea', { class: 'editor', rows: '12', spellcheck: 'false', autocapitalize: 'off', placeholder: 'A program that works', 'aria-label': 'Your program' });
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const note = h('p', { class: 'note', 'aria-live': 'polite' });
  const go = h('button', { type: 'submit', class: 'btn', text: 'Add it' });
  const form = h('form', { class: 'add-code', onsubmit: async (e) => {
    e.preventDefault();
    go.disabled = true; error.hidden = true;
    note.textContent = 'Making the tests from your program. This takes about half a minute.';
    const res = await post('/code/add', { title: title.value, problem: problem.value, code: code.value });
    go.disabled = false; note.textContent = '';
    if (!ctx.alive()) return;
    if (!res.ok) { error.textContent = res.error; error.hidden = false; return; }
    await loadLessons();
    const made = await post('/code', { lesson: res.data.lesson, friend: app.friend });
    if (made.ok) ctx.go(`code/${made.data.id}`);
    else ctx.go('home');
  } },
  h('label', { class: 'field-label', text: 'Name' }), title,
  h('label', { class: 'field-label', text: 'What it should do' }), problem,
  h('label', { class: 'field-label', text: 'A program that solves it' }), code,
  h('p', { class: 'note', text: `Your program stays hidden. You write it again from the first line, ${who} asks questions, and tests made from your program mark yours.` }),
  error, h('div', { class: 'actions' }, go, h('a', { class: 'btn quiet', href: '#home', text: 'Cancel' })), note);
  view.append(h('div', { class: 'page narrow' },
    h('p', { class: 'kicker' }, h('a', { class: 'link', href: '#home', text: 'Back to problems' })),
    h('h1', { text: 'Add your own code' }), form));
  code.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' || e.shiftKey) return;
    e.preventDefault();
    code.setRangeText('    ', code.selectionStart, code.selectionEnd, 'end');
  });
  return null;
}

// --- skill map: how each skill went across every problem that uses it ---------------------------------------
const pct = ([a, b]) => (b ? Math.round((100 * a) / b) : null);

export async function skillScreen(view, _arg, ctx) {
  const r = await loadLessons();
  if (!ctx.alive()) return null;
  const rows = app.skills || [];
  const page = h('div', { class: 'page' },
    h('p', { class: 'kicker' }, h('a', { class: 'link', href: '#home', text: 'Back to problems' })),
    h('h1', { text: 'Skill map' }));
  view.append(page);
  if (!r.ok) { page.append(h('p', { class: 'error', role: 'alert', text: r.error })); return null; }
  if (!rows.length) {
    page.append(h('p', { class: 'lead', text: `Nothing yet. Solve a problem with ${friendName(app.friend)} and each skill it uses gets a mark here.` }),
      h('p', { class: 'actions' }, h('a', { class: 'btn', href: '#home', text: 'Pick a problem' })));
    return null;
  }
  const bar = (label, pair) => {
    const p = pct(pair);
    return h('div', { class: 'skill-bar' },
      h('span', { class: 'skill-label', text: label }),
      h('span', { class: 'skill-track', role: 'img', 'aria-label': p == null ? 'not tried' : `${p} percent` },
        h('i', { style: `width:${p ?? 0}%`, data: { level: p == null ? 'none' : p >= 80 ? 'good' : p >= 50 ? 'some' : 'low' } })),
      h('span', { class: 'skill-num', text: pair[1] ? `${pair[0]} of ${pair[1]}` : '–' }));
  };
  // a skill lights up only when a practice problem that uses it was solved again days later, on your own
  const lit = rows.filter((row) => row.proven).length;
  page.append(h('p', { class: 'skills-lit' }, h('span', { class: 'learned-n', text: String(lit) }), ` of ${plural(rows.length, 'skill')} lit`),
    h('p', { class: 'lead', text: 'Lit: solved again two or seven days later, with no answer shown.' }),
    h('ul', { class: 'skills' }, rows.map((row) => h('li', { class: `skill${row.proven ? ' lit' : ''}` },
      h('h2', { class: 'skill-name' }, h('span', { class: 'skill-dot', 'aria-hidden': 'true' }), row.name,
        h('span', { class: 'skill-count', text: row.problems ? ` · ${plural(row.problems, 'problem')}` : '' })),
      h('p', { class: 'skill-proof', text: row.proven ? `Solved again later, on your own: ${plural(row.proven, 'time')}` : 'Not yet solved again later' }),
      bar('Tests', row.tests), bar('Predictions', row.predictions)))));
  return null;
}

// --- the end of an explain session: the code, the tests, the predictions, and where to look again -----------
const RANK = { wrong: 0, vague: 1, unseen: 2, clear: 3 };

/** Each code line gets the status of the part it belongs to; a line in several parts gets the worst one.
 *  `points` are rows with `lines` [first, last] and `status`. Returns how many lines were marked. */
export function markLines(rows, points) {
  const worst = new Map();
  for (const p of points || []) {
    if (!Array.isArray(p.lines) || !(p.status in RANK)) continue;
    for (let n = p.lines[0]; n <= p.lines[1]; n++) {
      if (!worst.has(n) || RANK[p.status] < RANK[worst.get(n)]) worst.set(n, p.status);
    }
  }
  rows.forEach((row, i) => { row.dataset.status = worst.get(i + 1) || ''; });
  return [...worst.values()].filter((st) => st !== 'unseen').length;
}

/** The end page of a session on the learner's code: `top` is the one conclusion and the place to look again,
 *  `body` the code with its coloured margin, the tests and the predictions. */
export function codeEnd(s) {
  const a = s.code_attempt;
  if (!a || !s.code) return { top: null, body: null };
  const m = s.mastery;
  const panel = codePanel(s.code.lines.join('\n'));
  const rows = [...panel.el.children];
  const byId = new Map(m.points.map((p) => [p.id, p]));
  const points = s.map.map((p) => ({ ...p, lines: p.lines || byId.get(p.id)?.lines }));
  const marked = markLines(rows, points);
  // one conclusion and one place to look again: the weakest part with lines, else a wrong prediction
  const weakest = points.filter((p) => p.status !== 'clear').sort((x, y) => RANK[x.status] - RANK[y.status])[0];
  const missed = a.predictions.find((p) => p.mark === 'wrong');
  const right = a.predictions.filter((p) => p.mark === 'right').length;
  const judged = a.predictions.filter((p) => p.mark !== 'guess').length;
  const passed = a.tests.filter((t) => t.passed).length;
  const works = a.tests.length > 0 && passed === a.tests.length;
  const start = works ? 'Your code works.' : `${passed} of ${a.tests.length} tests pass now.`;
  const where = (lines) => (lines ? (lines[0] === lines[1] ? ` Look again at line ${lines[0]}.` : ` Look again at lines ${lines[0]}–${lines[1]}.`) : '');
  let conclusion;
  let look = 0;
  if (weakest) {
    const name = byId.get(weakest.id)?.name || 'one part';
    look = weakest.lines?.[0] || 0;
    conclusion = [`${start} Understand “${name}” better.${where(weakest.lines)}`];
  } else if (missed) {
    conclusion = [`${start} One step still surprised you: `, ...withCode(missed.ask, missed.name), ' Trace it once more.'];
  } else if (!judged) {
    conclusion = [`${start} Try predicting a value before revealing it.`];
  } else {
    conclusion = [works ? 'You wrote it, predicted how it runs, and explained every part of it.'
      : `${start} You explained every part; run the tests again.`];
  }
  if (look) panel.light(look, 'lit');
  const nudges = a.help.filter((x) => x.why);
  const helpUsed = nudges.length ? `${friendName(s.friend)} stepped in ${nudges.length === 1 ? 'once' : `${nudges.length} times`} while you wrote${nudges.some((x) => x.puzzle) ? ', with the puzzle' : ''}` : '';
  const legend = marked ? h('p', { class: 'margin-key', 'aria-label': 'The margin' },
    h('span', { data: { status: 'clear' }, text: 'got it' }), h('span', { data: { status: 'vague' }, text: 'still fuzzy' }),
    h('span', { data: { status: 'wrong' }, text: 'doesn’t add up' })) : null;
  const top = h('p', { class: 'code-conclusion' }, conclusion);
  const body = h('section', { class: 'code-end' },
    h('div', { class: 'code-end-grid' },
      h('div', {}, h('h2', { text: 'Your code' }), panel.el, legend),
      h('div', {},
        h('h2', { text: `Tests: ${passed} of ${a.tests.length} pass` }),
        h('ul', { class: 'tests compact' }, a.tests.map((t) => h('li', { class: `test ${t.passed ? 'pass' : 'fail'}` },
          h('span', { class: 'test-mark', role: 'img', 'aria-label': t.passed ? 'passed' : 'failed', text: t.passed ? '✓' : '✗' }),
          h('span', { class: 'test-name', text: t.name })))),
        helpUsed ? h('p', { class: 'note', text: helpUsed }) : null,
        a.predictions.length ? [
          h('h2', { class: 'pred-head', text: judged ? `Predictions: ${right} of ${judged} right` : 'No predictions graded' }),
          h('div', { class: 'preds-wrap' }, h('table', { class: 'preds' },
            h('thead', {}, h('tr', {}, h('th', { text: 'Asked' }), h('th', { text: 'You said' }), h('th', { text: 'It was' }), h('th', { 'aria-label': 'Right or wrong' }))),
            h('tbody', {}, a.predictions.map((p) => h('tr', { data: { mark: p.mark } },
              h('td', {}, withCode(tidy(p.ask), p.name)), h('td', { class: 'quote', text: `“${p.said}”` }), h('td', {}, h('code', { text: p.answer })),
              h('td', { class: 'mark', 'aria-label': p.mark, text: p.mark === 'right' ? '✓' : p.mark === 'wrong' ? '✗' : '?' }))))))] : null)));
  return { top, body };
}
