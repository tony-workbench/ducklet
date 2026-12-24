// The Plan step's stage: the learner's words acted out next to what they should do, and the plan as a script.

import { stage as words } from './strings-code.js';
import { h, onResize, quoted, reducedMotion } from './dom.js';
import { inWindow, withTip } from './parts.js';

/** A value short enough for a bead: long decimals to five significant digits ("0.0047200…" -> "0.00472"). */
export function brief(v) {
  const s = String(v);
  if (/^-?\d*\.\d{5,}(e[-+]?\d+)?$/i.test(s) || /^-?\d+(\.\d+)?e[-+]?\d+$/i.test(s)) {
    return String(Number(Number(s).toPrecision(5)));
  }
  return s.length > 18 ? `${s.slice(0, 17)}…` : s;
}

/** A plan as its sentences. */
export function sentences(text) {
  return String(text || '')
    .split(/(?<=[.!?])\s+|\n+/)
    .map((t) => t.trim())
    .filter(Boolean);
}

/** A value on its bead; one that is cut short shows whole in a hint. */
function beadValue(value) {
  const short = brief(value);
  if (short === String(value)) return h('span', { class: 'bead-v', text: short });
  return withTip(h('span', { class: 'bead-v', tabindex: '0', text: short }), String(value));
}

function bead(act, value, i, name, side) {
  const off = act.split && act.split.name === name && i === act.split.at;
  const mark = off ? (side === 'yours' ? ' off' : ' on') : '';
  return h(
    'li',
    { class: `bead${mark}${value === '…' ? ' more' : ''}` },
    beadValue(value),
    off && side === 'yours' && act.blame ? h('span', { class: 'bead-tag', text: quoted(act.blame) }) : null,
  );
}

function lane(act, label, side, names) {
  const vars = act[side].vars;
  const row = (name) =>
    h(
      'div',
      { class: 'lane-row' },
      h('code', { class: 'lane-name', text: name }),
      h(
        'ol',
        { class: 'beads' },
        vars[name].map((value, i) => bead(act, value, i, name, side)),
      ),
    );
  return h(
    'div',
    { class: `lane ${side}` },
    h('p', { class: 'lane-label', text: label }),
    names.filter((name) => vars[name]).map(row),
  );
}

function tally(results) {
  if (!results.length) return null;
  const passed = results.filter((r) => r.passed).length;
  const dots = h(
    'span',
    {
      class: `stage-tally${passed === results.length ? ' all' : ''}`,
      role: 'img',
      tabindex: '0',
      'aria-label': words.tallyLabel(passed, results.length),
    },
    results.map((r) => h('span', { class: `dot${r.passed ? ' pass' : ''}` })),
  );
  const names = results.map((r) => `${r.passed ? '✓' : '✗'} ${r.name}`).join(' · ');
  return withTip(dots, names, 'bottom-left');
}

/** The words did what they should: there is nothing to put beside them. */
const asItShould = (act) => !act.split && !act.yours.error && act.got === act.expect;

function outcome(act, who) {
  const stopped = act.yours.error;
  const same = asItShould(act);
  const got = String(act.got).length <= 40 ? String(act.got) : brief(act.got);
  const box = (side, label, value) =>
    h(
      'div',
      { class: `res ${side}` },
      h('span', { class: 'res-label', text: label }),
      h('code', { class: 'res-v', text: value }),
    );
  return h(
    'div',
    { class: `stage-result ${stopped ? 'stopped' : same ? 'same' : 'differs'}` },
    box('yours', stopped ? words.gotStuck(who) : words.yoursGave, stopped ? words.error : got),
    same ? null : box('real', words.should, act.expect),
  );
}

/** What the friend did following the learner's words, next to what it should do. One lane per run, one row per
 *  variable, each value a bead that lights up in turn. The bead where the runs part is the one bright thing on
 *  the stage, with the learner's own words that made it hanging under it. `results` gives the tally. */
export function actStage(acted, who, results = []) {
  const act = { ...acted, yours: acted.yours || { vars: {} }, real: acted.real || { vars: {} } };
  const names = [...new Set([...Object.keys(act.yours.vars), ...Object.keys(act.real.vars)])];
  const stage = h(
    'div',
    { class: 'stage', role: 'group', 'aria-label': words.followed(who, act.call) },
    h('div', { class: 'stage-top' }, h('p', { class: 'stage-call' }, h('code', { text: act.call })), tally(results)),
    lane(act, words.yours, 'yours', names),
    Object.keys(act.real.vars).length && !asItShould(act) ? lane(act, words.real, 'real', names) : null,
    outcome(act, who),
  );
  if (!reducedMotion()) {
    // the beads light up one by one as the run goes; the bright one last
    [...stage.querySelectorAll('.bead')].forEach((b, i) => {
      b.style.animationDelay = `${Math.min(i, 24) * 80}ms`;
      b.classList.add('pop');
    });
  }
  return stage;
}

/** Brings the words under a bead into the window: at once when the stage is on the page, and with each new width. */
export function placeTags(stage) {
  const tags = [...stage.querySelectorAll('.bead-tag')];
  if (!tags.length) return;
  const place = () => tags.forEach((tag) => inWindow(tag, tag.parentElement));
  place();
  onResize(place).observe(stage);
}

const wordsOf = (text) => new Set(text.toLowerCase().match(/[a-z0-9]+/g) || []);

/** Which sentence holds the words that made the run go wrong: word for word, else the one sharing the most
 *  words with them (two at least); -1 when none does. */
export function blamedLine(lines, blame) {
  if (!blame) return -1;
  const exact = lines.findIndex((l) => l.toLowerCase().includes(blame));
  if (exact >= 0) return exact;
  const wanted = wordsOf(blame);
  const score = lines.map((l) => [...wordsOf(l)].filter((x) => wanted.has(x)).length);
  const best = Math.max(0, ...score);
  return best >= 2 ? score.indexOf(best) : -1;
}

/** The plan as a script, one sentence a line, the words that made the run go wrong marked. */
export function script(text, blame) {
  const lines = sentences(text);
  const want = String(blame || '')
    .toLowerCase()
    .replace(/[.!?]+$/, '')
    .trim();
  const hit = blamedLine(lines, want);
  return h(
    'ol',
    { class: 'script' },
    lines.map((line, i) => {
      if (i !== hit) return h('li', {}, h('span', { text: line }));
      const at = line.toLowerCase().indexOf(want);
      const marked =
        at < 0
          ? h('mark', { text: line })
          : [line.slice(0, at), h('mark', { text: line.slice(at, at + want.length) }), line.slice(at + want.length)];
      return h('li', { class: 'blamed' }, h('span', {}, marked));
    }),
  );
}
