"""What a page of the recorded demo tells about itself while a check plays it: scripts put in before the page's own."""

# The words under a bead wait beyond the left edge until they are placed. This looks as soon as the page has drawn them,
# before any frame: a slow computer may take long to reach the next one.
UNPLACED = """window.unplaced = 0;
  new MutationObserver(() => {
    for (const tag of document.querySelectorAll('.stage .bead-tag'))
      if (!tag.style.getPropertyValue('--nudge')) window.unplaced += 1;
  }).observe(document, { childList: true, subtree: true });"""

# Times are the page's own, frame by frame: how long a result was on the screen when the demo changed the program.
WATCH = """(() => {
  const watch = (window.watch = { changes: [], trail: [], sounds: new Set(), longest: 0, frames: 0, gap: 0, beat: performance.now() });
  const { play } = HTMLMediaElement.prototype;
  HTMLMediaElement.prototype.play = function (...given) {
    if (this instanceof HTMLAudioElement) {
      watch.sounds.add(this);
      this.asked = performance.now();
      for (const type of ['ended', 'pause', 'error']) this.addEventListener(type, () => watch.sounds.delete(this));
    }
    return play.apply(this, given);
  };
  const now = () => Math.round(performance.now());
  // the page waits for a voice that has started, and ten seconds for one that has not (demo-read.js)
  const heard = (sound) => sound.currentTime > 0 || performance.now() - sound.asked < 10000;
  const note = (what) => { watch.trail.push([now(), what]); watch.trail.splice(0, watch.trail.length - 60); };
  let pressing = false;
  let shown = '';
  let since = 0;
  const pressed = (event) => {
    pressing = true;
    note(`press ${event.target.textContent?.trim().slice(0, 30)}`);
    setTimeout(() => { pressing = false; }, 0);
  };
  window.addEventListener('click', pressed, true);
  document.addEventListener('input', ({ target }) => {
    if (!target.matches('.editor')) return;
    const failed = !!document.querySelector('.status-line.fail');
    watch.changes.push({ failed, pressing, read: now() - since, speaking: [...watch.sounds].some(heard), shown });
    note('the program changes');
  }, true);
  let ring = null;
  setInterval(() => {
    const pause = Math.round(performance.now() - watch.beat);
    watch.longest = Math.max(watch.longest, pause);
    watch.gap = Math.max(watch.gap, pause);
    watch.beat = performance.now();
  }, 100);
  const look = () => {
    requestAnimationFrame(look);
    watch.frames += 1;
    const text = ['.status-line', '.speech-text'].map((s) => document.querySelector(s)?.textContent || '').join('|');
    if (text !== shown) { shown = text; since = now(); note(text.slice(0, 80)); }
    const marked = document.querySelector('.demo-next');
    if (marked !== ring) { ring = marked; note(marked ? `ring on ${marked.textContent.trim()}` : 'no ring'); }
  };
  requestAnimationFrame(look);
})();"""

# The marked button when it has stayed the same for a moment, with a frame drawn since: the page is done with the step.
SETTLED = """() => new Promise((done) => {
  const mark = () => document.querySelector('.demo-next');
  const first = mark();
  const good = (el) => el && el === first && el.isConnected && !el.disabled && el.checkVisibility();
  if (!good(first)) return done(null);
  const text = first.textContent;
  setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(() =>
    done(good(mark()) && first.textContent === text ? first : null))), 300);
})"""

# What goes wrong on some computers, put in before the page's own scripts and before WATCH, which so sees each sound when
# the page asks for it, not only once it is heard.
FAULTS = {
    "never ends": """{ const { play } = HTMLMediaElement.prototype;
      HTMLMediaElement.prototype.play = function () {
        return this instanceof HTMLAudioElement ? Promise.resolve() : play.call(this); }; }""",
    "comes late": """{ const { play } = HTMLMediaElement.prototype;
      HTMLMediaElement.prototype.play = function () {
        if (!(this instanceof HTMLAudioElement)) return play.call(this);
        return new Promise((done, no) => { setTimeout(() => play.call(this).then(done, no), 8000); }); }; }""",
    # timers go on, but nothing new is drawn for six seconds after a failed result has come
    "late frames": """{ const ask = window.requestAnimationFrame.bind(window);
      let until = 0;
      window.requestAnimationFrame = (work) => ask((now) => {
        const left = until - performance.now();
        if (left > 0) setTimeout(() => ask(work), left); else work(now);
      });
      let failed = null;
      new MutationObserver(() => {
        const now = document.querySelector('.status-line.fail');
        if (now && now !== failed) until = performance.now() + 6000;
        failed = now;
      }).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] }); }""",
    # a visitor presses the button the moment it is there, before it is marked
    "early press": """addEventListener('click', ({ target }) => {
      if (!target.closest?.('button')?.textContent.includes('Change the plan')) return;
      const look = () => {
        const button = [...document.querySelectorAll('button')].find((b) => /^Act it out/.test(b.textContent.trim()));
        if (!button) return setTimeout(look, 0);
        if (button.matches('.demo-next')) console.error('marked already, so this shows nothing');
        button.click();
      };
      setTimeout(look, 0);
    }, true);""",
    # something small changes on the page all the time
    "never still": """addEventListener('DOMContentLoaded', () => {
      const spot = document.body.appendChild(document.createElement('i'));
      setInterval(() => spot.replaceChildren(document.createElement('b')), 100);
    });""",
    # the screen before Explain is still there with a box and a Send of its own when Explain is asked for
    "old screen": """addEventListener('click', ({ target }) => {
      if (!target.closest?.('button')?.textContent.includes('why it works')) return;
      const box = Object.assign(document.createElement('textarea'), { className: 'say-box' });
      const send = Object.assign(document.createElement('button'), { textContent: 'Send' });
      document.querySelector('.screen').append(box, send);
      box.addEventListener('input', () => console.error('the box of the screen before is filled'));
    }, true);""",
    # the friend offers help after 75 seconds without a press: here after one
    "long stillness": """{ const later = window.setTimeout.bind(window);
      window.setTimeout = (work, ms, ...given) => later(work, ms === 75000 ? 1000 : ms, ...given); }""",
}
