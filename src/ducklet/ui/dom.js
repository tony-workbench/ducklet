// Small helpers for building the page. Text always goes in as text nodes, never as HTML.

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'text') el.textContent = value;
    else if (key === 'data') Object.assign(el.dataset, value);
    else if (key === 'style') el.style.cssText = value;  // set through the style object: the page's policy refuses style attributes
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (typeof value === 'boolean') el[key] = value;
    else el.setAttribute(key, value);
  }
  add(el, kids);
  return el;
}

export function add(el, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

/** A screen that could not load: what happened, what to do, and a button that loads it again. `result` is what
 *  api.js gave; it has `down` (a title and what to do) when the server did not answer at all. */
export function trouble(result) {
  return h('div', { class: 'page narrow trouble', role: 'alert' },
    h('h1', { text: result.down?.title || 'That did not load' }),
    h('p', { class: 'lead', text: result.down?.hint || result.error }),
    h('button', { type: 'button', class: 'btn big', text: 'Try again', onclick: () => location.reload() }));
}

export const quoted = (text) => `“${text}”`;

/** A quote that ends a sentence and is then followed by another full stop ("… gaps.".) loses the extra one. */
export const tidy = (text) => String(text || '').replace(/([.!?…])(["”’']+)\./g, '$1$2');

/** A question with the first whole-word use of `name` in code type: text nodes and one <code>, never HTML. */
export function withCode(text, name) {
  const s = String(text || '');
  if (!name) return [s];
  const at = new RegExp(`(^|[^A-Za-z0-9_])(${String(name).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})(?![A-Za-z0-9_])`).exec(s);
  if (!at) return [s];
  const start = at.index + at[1].length;
  return [s.slice(0, start), h('code', { text: at[2] }), s.slice(start + at[2].length)];
}

/** A message as written: line breaks kept, and a fenced ``` block shown as code. */
export function richText(text, cls = '') {
  const out = [];
  const fence = /```[\w+-]*\n?([\s\S]*?)(?:```|$)/g;
  let at = 0;
  let m;
  const prose = (part) => { if (part.trim()) out.push(h('p', { class: `rich ${cls}`.trim(), text: part.replace(/^\n+|\n+$/g, '') })); };
  while ((m = fence.exec(String(text || ''))) !== null) {
    prose(text.slice(at, m.index));
    out.push(h('pre', { class: 'code-text rich-code', text: m[1].replace(/\n$/, '') }));
    at = fence.lastIndex;
    if (m[0].length === 0) break;
  }
  prose(String(text || '').slice(at));
  return out.length ? out : [h('p', { class: `rich ${cls}`.trim(), text: '' })];
}

/** A textarea that grows with what is typed, up to `max` pixels. */
export function autoGrow(box, max = 168) {
  const grow = () => {
    box.style.setProperty('height', 'auto');
    box.style.setProperty('height', `${Math.min(max, box.scrollHeight + 2)}px`);
  };
  box.addEventListener('input', grow);
  return grow;
}

export const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;

export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Whole days from now until a time in seconds, at least 1. */
export function daysUntil(seconds) {
  return Math.max(1, Math.ceil((seconds * 1000 - Date.now()) / 86400000));
}
