// Small helpers for building the page. Text always goes in as text nodes, never as HTML.

import { common } from './strings.js';

/** Watches an element's size. The work waits for the next frame: it may change sizes itself. */
export function onResize(work) {
  let asked = 0;
  return new ResizeObserver(() => {
    cancelAnimationFrame(asked);
    asked = requestAnimationFrame(work);
  });
}

/** Marks a box that scrolls while there is more to see on a side: the style sheet fades that edge (.scrolls). */
export function showsMore(el) {
  const draw = () => {
    el.classList.toggle('more-below', el.scrollHeight - el.clientHeight - el.scrollTop > 4);
    el.classList.toggle('more-left', el.scrollLeft > 4);
    el.classList.toggle('more-right', el.scrollWidth - el.clientWidth - el.scrollLeft > 4);
  };
  el.classList.add('scrolls');
  el.addEventListener('scroll', draw, { passive: true });
  onResize(draw).observe(el);
  return el;
}

/** The language of a text in Chinese, Japanese or Korean letters, else "". The rest of the page is English. */
export function langOf(text) {
  if (/[\u3040-\u30ff]/.test(text)) return 'ja';
  if (/[\uac00-\ud7af]/.test(text)) return 'ko';
  return /[\u4e00-\u9fff]/.test(text) ? 'zh' : '';
}

/** Puts a text in an element and says its language, for the voice of a screen reader and the right letters. */
export function setText(el, text) {
  el.textContent = text;
  const lang = langOf(text);
  if (lang) el.lang = lang;
  else if (el.lang) el.removeAttribute('lang');
}

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'text') setText(el, value);
    else if (key === 'data') Object.assign(el.dataset, value);
    // set through the style object: the page's policy refuses style attributes
    else if (key === 'style') el.style.cssText = value;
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
 *  api.js gave; it has `down` (a title and what to do) when the server did not answer or the page is locked. */
export function trouble(result) {
  return h(
    'div',
    { class: 'page narrow trouble', role: 'alert' },
    h('h1', { text: result.down?.title || common.notLoaded }),
    h('p', { class: 'lead', text: result.down?.hint || result.error }),
    h('button', {
      type: 'button',
      class: 'btn-pill-large-primary',
      text: common.tryAgain,
      onclick: () => location.reload(),
    }),
  );
}

export const quoted = (text) => `“${text}”`;

/** A quote that ends a sentence and is then followed by another full stop ("… gaps.".) loses the extra one. */
export const tidy = (text) => String(text || '').replace(/([.!?…])(["”’']+)\./g, '$1$2');

/** A question with the first whole-word use of `name` in code type: text nodes and one <code>, never HTML. */
export function withCode(text, name) {
  const s = String(text || '');
  if (!name) return [s];
  const word = String(name).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const at = new RegExp(`(^|[^A-Za-z0-9_])(${word})(?![A-Za-z0-9_])`).exec(s);
  if (!at) return [s];
  const start = at.index + at[1].length;
  return [s.slice(0, start), h('code', { text: at[2] }), s.slice(start + at[2].length)];
}

/** A message as written: line breaks kept, and a fenced ``` block shown as code. */
export function richText(text, cls = '') {
  const name = `rich ${cls}`.trim();
  // split on the fences: the odd pieces are what stood inside one
  const pieces = String(text || '').split(/```(?:[\w+-]*\n)?([\s\S]*?)(?:```|$)/);
  const out = pieces.flatMap((part, i) => {
    if (i % 2) return [showsMore(h('pre', { class: 'code-text rich-code', text: part.replace(/\n$/, '') }))];
    return part.trim() ? [h('p', { class: name, text: part.replace(/^\n+|\n+$/g, '') })] : [];
  });
  return out.length ? out : [h('p', { class: name, text: '' })];
}

/** A textarea that grows with what is typed, up to `max` pixels. Returns what fits it again. */
export function autoGrow(box, max = 168) {
  const grow = () => {
    box.style.setProperty('height', 'auto');
    box.style.setProperty('height', `${Math.min(max, box.scrollHeight + 2)}px`);
  };
  box.addEventListener('input', grow);
  return grow;
}

export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Whole days from now until a time in seconds, at least 1. */
export function daysUntil(seconds) {
  return Math.max(1, Math.ceil((seconds * 1000 - Date.now()) / 86400000));
}

const AGAIN_MS = 500;
/** Does `work`, and once more after a moment when it fails: a file can get lost on the way. */
export async function twice(work) {
  try {
    return await work();
  } catch {
    await pause(AGAIN_MS);
    return work();
  }
}

export const pause = (ms) =>
  new Promise((done) => {
    setTimeout(done, ms);
  });
