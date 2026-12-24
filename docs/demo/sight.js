// On a phone what the friend just said is brought into sight. In Write, in Explain and in Plan after a run the box to
// answer in stays at the foot of the window, over the rest of the page, and the words stay above it, however tall the box grows.

import { onResize } from './dom.js';

const ROUNDING = 2; // px: the same box measures a little more or less, depending on where the page stands

/** Keeps `line` above `foot`. `show()` brings it into sight; from then on it stays there when either of them or
 *  the page changes its size, until the learner scrolls it away. `stop()` ends that. */
export function keepInSight(line, foot) {
  let seen = false;
  let brought = -1; // where the page stood after the words were brought into sight
  let sizes = []; // of the line, the box and the page, when they were last looked at
  const phone = window.matchMedia('(max-width: 820px)'); // a wide page has room for both
  const overlaid = () => getComputedStyle(foot).position === 'sticky';
  const measure = () => [line, foot, document.body].map((el) => el.offsetHeight);
  const grown = () => measure().some((size, i) => Math.abs(size - sizes[i]) > ROUNDING);
  const look = () => {
    const box = line.getBoundingClientRect();
    const end = overlaid() ? foot.getBoundingClientRect().top : window.innerHeight;
    seen = box.height > 0 && box.bottom <= end + 1 && box.bottom > 0;
  };
  const show = () => {
    if (!phone.matches) return;
    line.style.setProperty('--foot-room', overlaid() ? `${foot.offsetHeight}px` : '0px'); // for its scroll margin
    line.scrollIntoView({ block: 'nearest' });
    brought = window.scrollY;
    look();
  };
  // the scroll of `show` itself is no scroll of the learner: the box may have grown by the time it is told here
  const scrolled = () => {
    if (window.scrollY === brought) return;
    if (grown()) return; // the browser moved the page because something grew: the watcher sees to it
    brought = -1;
    look();
  };
  const watcher = onResize(() => {
    if (seen) show();
    sizes = measure();
  });
  watcher.observe(line);
  watcher.observe(foot);
  watcher.observe(document.body); // what stands over the words has grown
  window.addEventListener('scroll', scrolled, { passive: true });
  return {
    show,
    stop() {
      watcher.disconnect();
      window.removeEventListener('scroll', scrolled);
    },
  };
}
