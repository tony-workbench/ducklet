// A traced run drawn step by step, the way Python Tutor does it. Frames on the left with their variables, lists
// and dicts on the right. Every variable keeps one colour for the whole run, a cell that just changed flashes,
// and each variable shows the values it has had so far (total: 0 → 2 → 6).

import { trace as words } from './strings-code.js';
import { h } from './dom.js';
import { withTip } from './parts.js';

const COLOURS = 8; // tokens.css has this many colours for names, light on the dark page
const PAST_SHOWN = 5; // values a variable had before, as many as fit in its row
const SVG = 'http://www.w3.org/2000/svg';

const isRef = (value) => !!value && 'ref' in value;

/** A traced value as Python would print it. */
export function render(value, heap, depth = 0) {
  if (value && 'r' in value) return value.r;
  if (value && 'v' in value) return pyRepr(value.v);
  const obj = heap[value?.ref];
  if (!obj || depth > 4) return '…';
  const items = obj.items || [];
  const r = (x) => render(x, heap, depth + 1);
  if (obj.type === 'list') return `[${items.map(r).join(', ')}${obj.more ? ', …' : ''}]`;
  if (obj.type === 'tuple') return `(${items.map(r).join(', ')}${items.length === 1 ? ',' : ''})`;
  if (obj.type === 'set') return items.length ? `{${items.map(r).join(', ')}}` : 'set()';
  if (obj.type === 'dict') return `{${items.map(([k, v]) => `${r(k)}: ${r(v)}`).join(', ')}}`;
  if (obj.type === 'function') return `<function ${obj.name}>`;
  return `${obj.name}(${items.map(([k, v]) => `${k}=${r(v)}`).join(', ')})`;
}

function pyRepr(v) {
  if (v === null) return 'None';
  if (v === true) return 'True';
  if (v === false) return 'False';
  if (typeof v !== 'string') return String(v);
  return `'${v.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n')}'`;
}

/** For each step, each frame's variables rendered, keyed "depth:frame:name". */
export function texts(steps) {
  return steps.map((s) => {
    const out = {};
    s.frames.forEach((f, i) => {
      for (const [name, value] of Object.entries(f.vars)) out[`${i}:${f.name}:${name}`] = render(value, s.heap);
    });
    return out;
  });
}

/** The values a variable has had up to step `i`. When its frame ended, the next call starts its own history. */
export function history(shown, i, key) {
  let seen = [];
  for (let j = 0; j <= i; j++) {
    const text = shown[j][key];
    if (text === undefined) seen = [];
    else if (seen[seen.length - 1] !== text) seen.push(text);
  }
  return seen;
}

// --- one step ------------------------------------------------------------------------------------------------
// `d` is what drawing one step needs: the step `s`, its number `i`, the rendered texts, and `targets`, the
// [dot, object id] pairs that get an arrow.

function valueCell(d, value, text) {
  if (!isRef(value)) return h('span', { class: 'tr-val', text });
  const dot = h('span', { class: 'tr-ref' });
  d.targets.push([dot, value.ref]);
  return dot;
}

/** The last five values; all of them in a hint when there were more. */
function pastValues(name, past) {
  const text = past.slice(-PAST_SHOWN).join(' → ');
  if (past.length <= PAST_SHOWN) return text;
  return withTip(h('span', { tabindex: '0', text }), words.been(name, past.join(', ')));
}

function variable(d, frame, depth, name, value) {
  const key = `${depth}:${frame.name}:${name}`;
  const now = d.shown[d.i][key];
  const changed = d.i > 0 && d.shown[d.i - 1][key] !== now;
  const past = isRef(value) ? [] : history(d.shown, d.i, key);
  return h(
    'div',
    { class: `tr-var${changed ? ' tr-flash' : ''}`, data: { colour: d.colourOf(name) } },
    h('span', { class: 'tr-name', text: name }),
    valueCell(d, value, now),
    past.length > 1 ? h('div', { class: 'tr-past' }, pastValues(name, past)) : null,
  );
}

function frameBox(d, frame, depth) {
  const top = depth === d.s.frames.length - 1;
  const whole = frame.name === 'global';
  const rows = Object.entries(frame.vars).map(([name, value]) => variable(d, frame, depth, name, value));
  if ('ret' in frame && !whole) {
    // the module "returning None" is an internal: beginners never see it
    rows.push(
      h(
        'div',
        { class: 'tr-var tr-ret tr-flash' },
        h('span', { class: 'tr-name', text: words.returns }),
        h('span', { class: 'tr-val', text: render(frame.ret, d.s.heap) }),
      ),
    );
  }
  return h(
    'div',
    { class: `tr-frame${top ? ' tr-top' : ''}` },
    h('div', { class: 'tr-fname', text: whole ? words.global : `${frame.name}()` }),
    rows.length ? rows : h('div', { class: 'tr-empty', text: words.nothingYet }),
  );
}

function itemCell(d, obj, was, item, n) {
  const pair = Array.isArray(item);
  const value = pair ? item[1] : item;
  const label = !pair ? String(n) : obj.type === 'dict' ? render(item[0], d.s.heap) : item[0];
  const changed = was && JSON.stringify(was.items?.[n]) !== JSON.stringify(item);
  return h(
    'div',
    { class: `tr-item${changed ? ' tr-flash' : ''}` },
    h('span', { class: 'tr-idx', text: label }),
    valueCell(d, value, isRef(value) ? '' : render(value, d.s.heap)),
  );
}

/** An object and, after it, the objects it holds, each drawn once. */
function objectBoxes(d, ref) {
  const obj = d.s.heap[ref];
  if (d.drawn.has(ref) || !obj) return [];
  d.drawn.add(ref);
  if (obj.type === 'function') {
    // a function is its name: the box says nothing else
    return [
      h('div', { class: 'tr-obj tr-fn', data: { id: ref } }, h('span', { class: 'tr-val', text: `${obj.name}()` })),
    ];
  }
  const items = obj.items || [];
  const was = d.steps[d.i - 1]?.heap?.[ref];
  const changed = was && JSON.stringify(was) !== JSON.stringify(obj);
  const box = h(
    'div',
    { class: `tr-obj${changed ? ' tr-changed' : ''}`, data: { id: ref } },
    h('div', { class: 'tr-type', text: obj.type === 'object' ? obj.name : obj.type }),
    h(
      'div',
      { class: 'tr-items' },
      items.map((item, n) => itemCell(d, obj, was, item, n)),
      items.length ? null : h('span', { class: 'tr-empty', text: words.emptyObject }),
    ),
  );
  const held = items.map((item) => (Array.isArray(item) ? item[1] : item)).filter(isRef);
  return [box, ...held.flatMap((value) => objectBoxes(d, value.ref))];
}

function whereNow(s) {
  if (s.event === 'error') return h('span', { class: 'tr-err', text: words.errorAt(s.line, s.error) });
  if (s.event !== 'return') return h('span', { text: words.runsNext(s.line) });
  const name = s.frames.at(-1)?.name;
  return h('span', { text: name === 'global' ? words.ends : words.returning(name) });
}

function svg(tag, attrs) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
}

function drawArrows(arrows, stage, heap, targets) {
  const box = stage.getBoundingClientRect();
  arrows.setAttribute('width', box.width);
  arrows.setAttribute('height', box.height);
  arrows.replaceChildren();
  for (const [from, ref] of targets) {
    const to = heap.querySelector(`[data-id="${ref}"]`);
    if (!to || !from.isConnected) continue;
    const a = from.getBoundingClientRect();
    const b = to.getBoundingClientRect();
    const x1 = a.left + a.width / 2 - box.left;
    const y1 = a.top + a.height / 2 - box.top;
    const x2 = b.left - box.left - 2;
    const y2 = b.top + 14 - box.top;
    arrows.append(svg('path', { d: `M${x1},${y1} C${x1 + 40},${y1} ${x2 - 40},${y2} ${x2},${y2}` }));
  }
}

/** Draws one trace into `el`. Returns { show(i), step, count }: the caller moves through the steps with show().
 *  `onShow(i, step)` runs after each draw (the code panel uses it to light the line). */
export function createTrace(el, data, { onShow } = {}) {
  const steps = data.steps || [];
  const shown = texts(steps);
  const colours = new Map();
  const colourOf = (name) => {
    if (!colours.has(name)) colours.set(name, String(colours.size % COLOURS));
    return colours.get(name);
  };
  const frames = h('div', { class: 'tr-frames' });
  const heap = h('div', { class: 'tr-heap' });
  const out = h('pre', { class: 'tr-out', data: { empty: words.noneYet } });
  const where = h('p', { class: 'tr-where' });
  const arrows = svg('svg', { class: 'tr-arrows', 'aria-hidden': 'true' });
  const stage = h(
    'div',
    { class: 'tr-stage' },
    h('div', { class: 'tr-head' }, h('span', { text: words.frames }), h('span', { text: words.objects })),
    h('div', { class: 'tr-cols' }, frames, heap),
    arrows,
  );
  el.replaceChildren(
    where,
    stage,
    h('div', { class: 'tr-print' }, h('span', { class: 'tr-label', text: words.printed }), out),
  );
  let at = -1;

  function show(wanted) {
    const i = Math.max(0, Math.min(steps.length - 1, wanted));
    const s = steps[i];
    if (!s) return;
    const d = { s, i, steps, shown, colourOf, targets: [], drawn: new Set() };
    frames.replaceChildren(...s.frames.map((f, depth) => frameBox(d, f, depth)));
    heap.replaceChildren(...d.targets.slice().flatMap(([, ref]) => objectBoxes(d, ref)));
    out.textContent = s.out || '';
    where.replaceChildren(h('span', { class: 'tr-step', text: words.step(i + 1, steps.length) }), whereNow(s));
    at = i;
    requestAnimationFrame(() => drawArrows(arrows, stage, heap, d.targets));
    onShow?.(i, s);
  }

  return {
    show,
    get step() {
      return at;
    },
    count: steps.length,
  };
}
