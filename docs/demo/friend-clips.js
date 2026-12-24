// The friend's motion clips, played over the sprite. Clips are fetched two at a time, and a play always ends with
// a reason, so the page can tell a clip that ended from one the browser would not play.

import { h, reducedMotion } from './dom.js';

const AT_ONCE = 2; // clips being fetched ahead at the same time
const LONGEST_FETCH_MS = 10000; // a fetch this slow gives its place to the next one
const STALLED_MS = 4000; // a clip that has not moved for this long is given up
const LOOK_MS = 250;

const waiting = []; // clips to fetch ahead, in order
let fetching = 0;

function fetchNext() {
  while (fetching < AT_ONCE && waiting.length) {
    const video = waiting.shift();
    if (video.preload === 'auto') continue; // it was played meanwhile: the browser has it
    fetching += 1;
    let timer = 0;
    const done = () => {
      clearTimeout(timer);
      video.removeEventListener('canplaythrough', done);
      video.removeEventListener('error', done);
      fetching -= 1;
      fetchNext();
    };
    timer = setTimeout(done, LONGEST_FETCH_MS);
    video.addEventListener('canplaythrough', done);
    video.addEventListener('error', done);
    video.preload = 'auto';
    video.load();
  }
}

/** Calls `stalled` once something that plays has not moved for `limit` ms. Time in a hidden tab does not count:
 *  browsers pause media there. Returns what stops the watch. */
export function watchProgress(media, stalled, limit = STALLED_MS) {
  let at = -1;
  let still = 0;
  let last = performance.now();
  const timer = setInterval(() => {
    const now = performance.now();
    const passed = now - last;
    last = now;
    if (document.hidden) return;
    if (media.currentTime !== at) {
      at = media.currentTime;
      still = 0;
      return;
    }
    still += Math.min(passed, LOOK_MS * 4); // a timer that slept with the tab counts as one look
    if (still < limit) return;
    clearInterval(timer);
    stalled();
  }, LOOK_MS);
  return () => clearInterval(timer);
}

/** The clips of one friend inside `root`. `play` resolves to why it ended: 'ended', 'off' (clips are off),
 *  'refused' (the browser would not start it), 'error', 'stalled', or 'replaced' by another clip. */
export class Clips {
  videos = new Map();
  kind = ''; // what kind of clip plays now: '' for none
  replace = null; // ends the promise of the clip that plays

  constructor(root, id) {
    this.root = root;
    this.id = id;
  }

  video(name) {
    if (!this.videos.has(name)) {
      const video = h('video', {
        class: 'friend-clip',
        src: `assets/${this.id}/${name}.mp4`,
        preload: 'none',
        playsinline: '',
        muted: true,
        'aria-hidden': 'true',
      });
      this.videos.set(name, video);
      this.root.append(video);
    }
    return this.videos.get(name);
  }

  stop() {
    this.kind = '';
    for (const video of this.videos.values()) {
      video.classList.remove('on');
      video.pause();
    }
    const end = this.replace;
    this.replace = null;
    end?.('replaced');
  }

  play(name, kind = 'action') {
    if (!name || reducedMotion() || !this.root.isConnected) return Promise.resolve('off');
    this.stop();
    this.kind = kind;
    return this.start(this.video(name));
  }

  start(video) {
    return new Promise((resolve) => {
      const listening = new AbortController();
      const { signal } = listening;
      let unwatch = null;
      const end = (why) => {
        if (signal.aborted) return;
        listening.abort();
        unwatch();
        resolve(why);
        if (this.replace !== end) return;
        this.replace = null;
        this.stop();
      };
      this.replace = end;
      unwatch = watchProgress(video, () => end('stalled'));
      video.addEventListener('playing', () => video.classList.add('on'), { signal });
      video.addEventListener('ended', () => end('ended'), { signal });
      video.addEventListener('error', () => end('error'), { signal });
      video.preload = 'auto';
      if (video.readyState) video.currentTime = 0;
      video.play().catch(() => end(video.error ? 'error' : 'refused'));
    });
  }

  /** Fetches clips ahead, at most two at a time over all friends. */
  warm(names) {
    if (reducedMotion()) return;
    waiting.push(...names.map((name) => this.video(name)).filter((video) => video.preload === 'none'));
    fetchNext();
  }

  destroy() {
    this.stop();
    for (const video of this.videos.values()) {
      const place = waiting.indexOf(video);
      if (place >= 0) waiting.splice(place, 1);
    }
  }
}
