// The small pieces every screen shares: buttons, the error line, the thinking dots, a hint on hover, links back.

import { common } from './strings.js';
import { h } from './dom.js';

/** The class of a button: `btn-{shape}-{size}-{kind}` (button.css). `.btn` stays the name of a medium primary. */
export function buttonClass(kind = 'primary', size = 'medium', more = '') {
  const alias = kind === 'primary' && size === 'medium' ? 'btn ' : '';
  return `${alias}btn-pill-${size}-${kind} ${more}`.trim();
}

/** A button: `kind` is primary, secondary or text; `size` large, medium or small. The rest are its attributes. */
export function button({ kind, size, class: more, ...props }, ...kids) {
  return h('button', { type: 'button', class: buttonClass(kind, size, more), ...props }, ...kids);
}

/** A link that looks like a button. */
export function linkButton({ kind, size, class: more, ...props }, ...kids) {
  return h('a', { class: buttonClass(kind, size, more), ...props }, ...kids);
}

/** Changes the kind of a button that is on the page. */
export function setKind(el, kind, size = 'medium') {
  for (const name of Array.from(el.classList)) {
    if (name === 'btn' || name.startsWith('btn-pill-')) el.classList.remove(name);
  }
  el.classList.add(...buttonClass(kind, size).split(' '));
}

/** A button at work says so in its own words ("Saving…"). Whether it can be pressed is a separate matter.
 *  Returns what puts its words back. */
export function working(el, label) {
  const was = el.textContent;
  el.textContent = label;
  el.setAttribute('aria-busy', 'true');
  return (after = was) => {
    el.textContent = after;
    el.removeAttribute('aria-busy');
  };
}

export const homeLink = (kind) => linkButton({ kind, href: '#home', text: common.back });
export const backLine = () => h('p', { class: 'kicker' }, h('a', { class: 'link', href: '#home', text: common.back }));

/** The line that says what went wrong, hidden while nothing did. With `repeat` it ends in "Try again", which does
 *  that. */
export function errorLine() {
  const el = h('p', { class: 'error', role: 'alert', hidden: true });
  const show = (text, repeat = null) => {
    const press = () => {
      show('');
      repeat();
    };
    const again = repeat ? button({ kind: 'secondary', size: 'small', text: common.tryAgain, onclick: press }) : null;
    el.replaceChildren(...[text || '', again].filter(Boolean));
    el.hidden = !text;
  };
  return { el, show };
}

/** Three dots that hop one after another while the friend thinks. `label` is said to a screen reader, or shown
 *  beside the dots with `seen`. */
export function thinkingDots(label, { seen = false, on = true } = {}) {
  const words = h('span', { class: seen ? 'think-words' : 'sr' });
  const el = h(
    'span',
    { class: 'think', role: 'status' },
    words,
    h('span', { class: 'think-dots', 'aria-hidden': 'true' }, h('i'), h('i'), h('i')),
  );
  const set = (now) => {
    el.classList.toggle('on', now);
    words.textContent = now ? label : '';
  };
  set(on);
  return { el, set };
}

/** Moves a label that hangs on another part sideways, so far that it stays inside the window. Until then its style
 *  sheet keeps it one window further left, where it is measured: there it cannot make the page wider. `on`: the part
 *  it is centred on, if that may still be growing onto the page; only its middle stays where it is. */
export function inWindow(el, on) {
  el.style.removeProperty('--nudge');
  const { left, right } = (on || el).getBoundingClientRect();
  const middle = (left + right) / 2 + (on ? 0 : window.innerWidth);
  const room = el.offsetWidth / 2 + 8;
  const free = document.documentElement.clientWidth;
  el.style.setProperty('--nudge', `${Math.max(room - middle, Math.min(0, free - room - middle))}px`);
}

let tips = 0;
/** Puts a hint on an element: it shows on hover and on keyboard focus, and Escape puts it away.
 *  `side`: top, bottom, left, right, or a corner such as top-left. */
export function withTip(el, text, side = 'top') {
  const tip = h('span', { class: 'tip', role: 'tooltip', id: `tip-${++tips}`, data: { side }, text });
  const wrap = h('span', { class: 'tip-wrap' }, el, tip);
  const place = () => inWindow(tip, side === 'top' || side === 'bottom' ? wrap : null);
  el.setAttribute('aria-describedby', tip.id);
  wrap.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') wrap.classList.add('tip-off');
  });
  wrap.addEventListener('pointerenter', place);
  wrap.addEventListener('pointerleave', () => wrap.classList.remove('tip-off'));
  wrap.addEventListener('focusin', () => {
    wrap.classList.remove('tip-off');
    place();
  });
  return wrap;
}

/** Enter sends the form of a box; Shift+Enter is a new line. */
export function enterSends(box, send) {
  box.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    send();
  });
}

/** Tab indents, as in an editor. */
export function tabIndents(box) {
  box.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' || e.shiftKey) return;
    e.preventDefault();
    box.setRangeText('    ', box.selectionStart, box.selectionEnd, 'end');
    box.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
