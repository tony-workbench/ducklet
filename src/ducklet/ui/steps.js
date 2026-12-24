// The strip of the five steps on top of a problem: Understand, Plan, Write, Trace, Explain.

import { steps as words } from './strings-code.js';
import { h, onResize, showsMore } from './dom.js';

const KEYS = ['understand', 'plan', 'write', 'trace', 'explain'];

/** A step in `go` (key -> function) is a button, unless it is the current one. */
export function stepsStrip(current, done, go = {}) {
  const strip = h('ol', { class: 'code-steps', 'aria-label': words.label });
  KEYS.forEach((key, i) => {
    if (i) strip.append(h('li', { class: 'sep', 'aria-hidden': 'true', text: '›' }));
    const text = `${done.includes(key) ? '✓ ' : ''}${words[key]}`;
    const open = key !== current && go[key];
    strip.append(
      h(
        'li',
        {
          class: `code-step${done.includes(key) ? ' done' : ''}${open ? ' can-go' : ''}`,
          'aria-current': key === current ? 'step' : null,
        },
        open ? h('button', { type: 'button', class: 'step-go', text, onclick: go[key] }) : text,
      ),
    );
  });
  return strip;
}

/** On a narrow screen: when the steps do not fit they stand closer (`tight`), and if that is not enough the strip scrolls
 *  sideways, with the current step in view. */
export function showCurrent(strip) {
  showsMore(strip);
  const now = strip.querySelector('[aria-current]');
  if (!now) return;
  const fit = () => {
    strip.classList.remove('tight');
    strip.classList.toggle('tight', strip.scrollWidth > strip.clientWidth);
    strip.scrollLeft = now.offsetLeft - (strip.clientWidth - now.offsetWidth) / 2;
  };
  fit();
  onResize(fit).observe(strip);
}
