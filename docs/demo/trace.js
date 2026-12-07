// The trace step: the learner's own program drawn step by step, the way Python Tutor does it. Frames on the left
// with their variables, lists and dicts on the right. Every variable keeps one colour for the whole run, a cell
// that just changed flashes, and each variable shows the values it has had so far (total: 0 → 2 → 6).

import { h } from './dom.js';

// Catppuccin Latte's accents, darkened where needed so a name keeps 4.5:1 on white
const COLOURS = ['#89b4fa', '#cba6f7', '#fab387', '#a6e3a1', '#94e2d5', '#f38ba8', '#b4befe', '#f9e2af'];  // Catppuccin Mocha: light on the dark page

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
  if (typeof v === 'string') return `'${v.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n')}'`;
  if (typeof v === 'number' && Number.isInteger(v) && String(v).indexOf('e') < 0) return String(v);
  return String(v);
}

/** For each step, each frame's variables rendered, keyed "depth:frame:name". */
function texts(steps) {
  return steps.map((s) => {
    const out = {};
    s.frames.forEach((f, i) => {
      for (const [name, value] of Object.entries(f.vars)) out[`${i}:${f.name}:${name}`] = render(value, s.heap);
    });
    return out;
  });
}

/**
 * Draws one trace into `el`. Returns { show(i), step, count, steps } — the caller moves through steps with show().
 * `opts.onShow(i, step)` runs after each draw (the code panel uses it to light the line).
 */
export function createTrace(el, data, opts = {}) {
  const steps = data.steps || [];
  const shown = texts(steps);
  const colour = {};
  let next = 0;
  const colourOf = (name) => (colour[name] ??= COLOURS[next++ % COLOURS.length]);

  const frameCol = h('div', { class: 'tr-frames' });
  const heapCol = h('div', { class: 'tr-heap' });
  const out = h('pre', { class: 'tr-out' });
  const where = h('p', { class: 'tr-where' });
  const arrows = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  arrows.setAttribute('class', 'tr-arrows');
  const stage = h('div', { class: 'tr-stage' }, h('div', { class: 'tr-head' }, h('span', { text: 'Frames' }), h('span', { text: 'Objects' })),
    h('div', { class: 'tr-cols' }, frameCol, heapCol), arrows);
  el.replaceChildren(where, stage, h('div', { class: 'tr-print' }, h('span', { class: 'tr-label', text: 'Printed' }), out));
  let at = -1;

  function history(i, key) {
    let seen = [];
    for (let j = 0; j <= i; j++) {
      const t = shown[j][key];
      if (t === undefined) seen = [];  // the frame ended: the next call starts its own history
      else if (seen[seen.length - 1] !== t) seen.push(t);
    }
    return seen;
  }

  function show(i) {
    i = Math.max(0, Math.min(steps.length - 1, i));
    const s = steps[i];
    if (!s) return;
    const before = i > 0 ? shown[i - 1] : {};
    frameCol.replaceChildren();
    heapCol.replaceChildren();
    const targets = [];
    s.frames.forEach((f, depth) => {
      const rows = Object.entries(f.vars).map(([name, value]) => {
        const key = `${depth}:${f.name}:${name}`;
        const changed = i > 0 && before[key] !== shown[i][key];
        const past = history(i, key);
        const cell = value && 'ref' in value
          ? h('span', { class: 'tr-ref', data: { ref: value.ref } })
          : h('span', { class: 'tr-val', text: shown[i][key] });
        if (value && 'ref' in value) targets.push([cell, value.ref]);
        return h('div', { class: `tr-var${changed ? ' tr-flash' : ''}`, style: `--c:${colourOf(name)}` },
          h('span', { class: 'tr-name', text: name }), cell,
          past.length > 1 && !(value && 'ref' in value)
            ? h('span', { class: 'tr-past', text: past.slice(-5).join(' → '), title: `${name} has been ${past.join(', ')}` }) : null);
      });
      if ('ret' in f && f.name !== 'global') {  // the module "returning None" is an internal: beginners never see it
        rows.push(h('div', { class: 'tr-var tr-ret tr-flash' }, h('span', { class: 'tr-name', text: 'returns' }),
          h('span', { class: 'tr-val', text: render(f.ret, s.heap) })));
      }
      frameCol.append(h('div', { class: `tr-frame${depth === s.frames.length - 1 ? ' tr-top' : ''}` },
        h('div', { class: 'tr-fname', text: f.name === 'global' ? 'Global frame' : `${f.name}()` }),
        rows.length ? rows : h('div', { class: 'tr-empty', text: 'nothing yet' })));
    });
    const drawn = new Set();
    const drawObj = (ref) => {
      if (drawn.has(ref) || !s.heap[ref]) return;
      drawn.add(ref);
      const obj = s.heap[ref];
      const was = steps[i - 1]?.heap?.[ref];
      const changed = was && JSON.stringify(was) !== JSON.stringify(obj);
      let body;
      if (obj.type === 'function') {  // a function is its name: the box says nothing else
        heapCol.append(h('div', { class: 'tr-obj tr-fn', data: { id: ref } }, h('span', { class: 'tr-val', text: `${obj.name}()` })));
        return;
      } else {
        body = h('div', { class: 'tr-items' }, (obj.items || []).map((item, n) => {
          const pair = Array.isArray(item);
          const val = pair ? item[1] : item;
          const label = pair ? (obj.type === 'dict' ? render(item[0], s.heap) : item[0]) : String(n);
          const cell = val && 'ref' in val ? h('span', { class: 'tr-ref' }) : h('span', { class: 'tr-val', text: render(val, s.heap) });
          if (val && 'ref' in val) targets.push([cell, val.ref]);
          const old = was?.items?.[n];
          return h('div', { class: `tr-item${was && JSON.stringify(old) !== JSON.stringify(item) ? ' tr-flash' : ''}` },
            h('span', { class: 'tr-idx', text: label }), cell);
        }), (obj.items || []).length ? null : h('span', { class: 'tr-empty', text: 'empty' }));
      }
      heapCol.append(h('div', { class: `tr-obj${changed ? ' tr-changed' : ''}`, data: { id: ref } },
        h('div', { class: 'tr-type', text: obj.type === 'object' ? obj.name : obj.type }), body));
      for (const item of obj.items || []) {
        const val = Array.isArray(item) ? item[1] : item;
        if (val && 'ref' in val) drawObj(val.ref);
      }
    };
    for (const [, ref] of targets.slice()) drawObj(ref);
    out.textContent = s.out || '';
    where.replaceChildren(
      h('span', { class: 'tr-step', text: `Step ${i + 1} of ${steps.length}` }),
      s.event === 'error' ? h('span', { class: 'tr-err', text: `line ${s.line} stopped: ${s.error}` })
        : s.event === 'return' ? h('span', { text: s.frames.at(-1)?.name === 'global' ? 'the program ends' : `${s.frames.at(-1)?.name}() is returning` })
          : h('span', { text: `line ${s.line} runs next` }));
    at = i;
    requestAnimationFrame(() => drawArrows(targets));
    opts.onShow?.(i, s);
  }

  function drawArrows(targets) {
    const box = stage.getBoundingClientRect();
    arrows.setAttribute('width', box.width);
    arrows.setAttribute('height', box.height);
    arrows.replaceChildren();
    for (const [from, ref] of targets) {
      const to = heapCol.querySelector(`[data-id="${ref}"]`);
      if (!to || !from.isConnected) continue;
      const a = from.getBoundingClientRect();
      const b = to.getBoundingClientRect();
      const x1 = a.left + a.width / 2 - box.left;
      const y1 = a.top + a.height / 2 - box.top;
      const x2 = b.left - box.left - 2;
      const y2 = b.top + 14 - box.top;
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', `M${x1},${y1} C${x1 + 40},${y1} ${x2 - 40},${y2} ${x2},${y2}`);
      arrows.append(path);
      const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      dot.setAttribute('cx', x1); dot.setAttribute('cy', y1); dot.setAttribute('r', 3);
      arrows.append(dot);
    }
  }

  return { show, get step() { return at; }, count: steps.length, steps };
}
