// The summary's one list of the parts: each with its status and the learner's own words, said once. A turn said
// out loud shows as its sentences with how it came out and, while this page still holds the recording, a play
// button; a typed part shows the words that were judged.

import { h, quoted } from './dom.js';
import { RANK } from './code-panel.js';
import { clipsOf, spokenTurn } from './replay.js';
import { replay as replayWords, summary as words } from './strings-session.js';

const CODE_HEADINGS = new Set(['Your code', 'The problem']); // in a code lesson the lines say more
const LONG_PAUSE_MS = 1500; // a gap in the strip this long carries its seconds

/** A part's status in two or three words. */
function statusTag(point) {
  if (point.status !== 'clear') return { vague: words.fuzzy, wrong: words.wrong, unseen: words.unseen }[point.status];
  if (point.on_your_own) return words.gotIt;
  return point.told ? words.toldFirst : words.withHelp;
}

/** Where to look and how much help it took, in a few words. */
function partMeta(point) {
  const meta = [];
  const [a, b] = point.lines || [];
  if (a) meta.push(a === b ? words.line(a) : words.lines(a, b));
  else if (point.section && !CODE_HEADINGS.has(point.section)) meta.push(words.reread(point.section));
  if (!point.told && point.hint) meta.push(words.hintUsed(point.hint));
  return meta.join(' · ');
}

/** The stretches of a spoken turn: [kind, ms] pairs of speech and pauses. A pure function. */
export function stretches(total, pauses) {
  const parts = [];
  let at = 0;
  for (const p of pauses || []) {
    if (!(p.length_ms > 0 && p.start_ms >= 0 && p.start_ms < total)) continue;
    if (p.start_ms > at) parts.push(['speech', p.start_ms - at]);
    parts.push(['pause', Math.min(p.length_ms, total - p.start_ms)]);
    at = p.start_ms + p.length_ms;
  }
  if (at < total) parts.push(['speech', total - at]);
  return parts;
}

/** A spoken turn drawn as a strip: speech as solid stretches, each pause as a gap, in proportion. It draws itself
 *  from left to right, so a turn with long pauses visibly stalls. */
function speechStrip(row) {
  const total = Number(row.speaking_ms) || 0;
  if (!total) return null;
  const piece = ([kind, ms]) =>
    h(
      'i',
      { class: kind, style: `flex-grow:${ms}` },
      kind === 'pause' && ms >= LONG_PAUSE_MS ? h('b', { text: replayWords.seconds(ms) }) : null,
    );
  return h(
    'span',
    { class: 'said-strip', 'aria-hidden': 'true', style: `--secs:${Math.min(8, Math.max(2, total / 1000))}` },
    h('span', { class: 'said-track' }, stretches(total, row.pauses).map(piece)),
    h('span', { class: 'said-length', text: replayWords.seconds(total) }),
  );
}

/** Parts explained in the same turn, or with the same words, share a row; the weakest rows come first.
 *  A pure function: [{ parts, entry, words, claim, rank }]. */
export function groupParts(mastery, log) {
  const turns = new Map((mastery.turns || []).map((row) => [row.turn, row]));
  const delivered = new Map((mastery.delivery || []).map((row) => [row.id, row]));
  const mine = log.filter((entry) => entry.who === 'you' && entry.text);
  const spokenFor = (p) => {
    const said = delivered.get(p.id);
    if (said) return mine.find((e) => e.turn === said.turn) || null;
    const found = p.quote ? [...mine].reverse().find((e) => e.text.includes(p.quote)) : null;
    return found && turns.has(found.turn) ? found : null;
  };
  const rows = new Map();
  for (const p of mastery.points) {
    const own = p.status === 'wrong' && p.claim ? p.claim : p.quote;
    const entry = spokenFor(p);
    const key = entry ? `turn:${entry.turn}` : own ? `words:${own}` : `part:${p.id}`;
    const claim = !entry && p.status === 'wrong' && !!p.claim;
    if (!rows.has(key)) rows.set(key, { parts: [], entry, words: own, claim, turn: turns.get(entry?.turn) || null });
    rows.get(key).parts.push(p);
  }
  return [...rows.values()]
    .map((row) => ({ ...row, rank: Math.min(...row.parts.map((p) => RANK[p.status])) }))
    .sort((a, b) => a.rank - b.rank);
}

function saidWords(row, spoken) {
  if (spoken) return spoken.words;
  if (!row.words) return null;
  if (!row.claim) return h('blockquote', { class: 'point-quote', text: quoted(row.words) });
  return h(
    'p',
    { class: 'point-claim' },
    h('span', { class: 'point-label', text: words.youSaid }),
    h('span', { text: quoted(row.words) }),
  );
}

function partName(p) {
  const meta = partMeta(p);
  return h(
    'li',
    {},
    h('h3', { class: 'part-name', text: p.name }),
    h('span', { class: 'tag', data: { status: p.status }, text: statusTag(p) }),
    meta ? h('span', { class: 'point-meta', text: meta }) : null,
  );
}

function partRow(sessionId, row, n) {
  const { turn } = row;
  const spoken = turn ? spokenTurn(row.entry, turn, clipsOf(sessionId, row.entry.turn), speechStrip) : null;
  const status = Object.keys(RANK).find((key) => RANK[key] === row.rank);
  const verdict = turn?.verdict === 'hesitant' ? words.hesitantWhy(turn.reason) : words.fluent;
  return h(
    'li',
    {
      class: spoken ? 'part spoken' : 'part',
      data: { status, verdict: turn ? turn.verdict : 'typed' },
      style: `--n:${n}`,
    },
    h('div', { class: 'part-head' }, spoken?.button, h('ul', { class: 'part-names' }, row.parts.map(partName))),
    spoken
      ? h(
          'div',
          { class: 'part-said', data: { verdict: turn.verdict } },
          spoken.strip,
          h('span', { class: 'part-verdict', text: verdict }),
        )
      : null,
    saidWords(row, spoken),
  );
}

export function partsBlock(s) {
  const rows = groupParts(s.mastery, s.log);
  const spoken = rows.filter((row) => row.turn);
  const gone = spoken.length > 0 && !spoken.some((row) => clipsOf(s.id, row.entry.turn).length);
  return h(
    'section',
    { class: 'parts-block' },
    h('h2', { text: words.eachPart }),
    h(
      'ol',
      { class: 'parts' },
      rows.map((row, n) => partRow(s.id, row, n)),
    ),
    gone ? h('p', { class: 'said-note', text: words.recordingGone }) : null,
  );
}
