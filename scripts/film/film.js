// Runs in the page before its own code, for scripts/make_demo_video.py. The page then lives on the film's clock: a
// style animation, a friend's clip and a friend's voice are each where they would be at that moment, however long the
// picture took to draw. Playwright's clock drives the timers; `film.tick(now)` does the rest, once a picture.

(() => {
  const film = {
    now: 0, // milliseconds of the film's clock
    heard: [], // what began or ended since the last look: {on, id, url, seconds} or {off, id}
    typing: null,
    wanted: new WeakMap(), // box -> the text the recording would put in it at once: the film types it instead
    pointer: { x: 720, y: 640, from: null },
  };
  window.film = film;
  const animations = new Map();
  const videos = new Set();
  const waits = new Set();
  const hold = (promise) => {
    waits.add(promise);
    promise.finally(() => waits.delete(promise));
  };

  // --- the friends' clips: each picture is sought, never played ---
  const files = new Map();
  const local = (url) => {
    if (!files.has(url)) files.set(url, fetch(url).then((r) => r.blob()).then((b) => URL.createObjectURL(b)));
    return files.get(url);
  };
  const once = (el, name) => new Promise((resolve) => el.addEventListener(name, resolve, { once: true }));
  const seek = async (video, at) => {
    if (Math.abs(video.currentTime - at) < 0.001) return;
    const there = once(video, 'seeked');
    video.currentTime = at;
    await there;
  };
  HTMLVideoElement.prototype.play = function play() {
    const video = this;
    const run = async () => {
      if (!video.dataset.local) {
        video.dataset.local = '1';
        const ready = once(video, 'loadeddata');
        video.src = await local(video.src);
        await ready;
      }
      await seek(video, 0.0011);
      video.film = { from: film.now };
      videos.add(video);
      video.dispatchEvent(new Event('playing'));
    };
    const started = run();
    hold(started);
    return started;
  };
  HTMLVideoElement.prototype.pause = function pause() {
    videos.delete(this);
  };

  // a voice the page holds as a blob still has to be found again as a file
  const from = new WeakMap(); // blob -> the address it came from
  const named = new Map(); // object URL -> that address
  const ownBlob = Response.prototype.blob;
  Response.prototype.blob = async function blob() {
    const made = await ownBlob.call(this);
    from.set(made, new URL(this.url).pathname.slice(1));
    return made;
  };
  const ownUrl = URL.createObjectURL;
  URL.createObjectURL = (made) => {
    const url = ownUrl.call(URL, made);
    if (from.has(made)) named.set(url, from.get(made));
    return url;
  };

  // --- the friends' voices: silent here, written down with their moment, mixed into the film later ---
  let voices = 0;
  let speaking = null; // {id, from, samples, rate, seconds, el}
  const decoder = new OfflineAudioContext(1, 1, 44100);
  const decode = (url) =>
    fetch(url)
      .then((r) => r.arrayBuffer())
      .then((b) => decoder.decodeAudioData(b));
  window.Audio = function FilmAudio(url) {
    const el = document.createElement('audio');
    const id = ++voices;
    let mine = null;
    Object.defineProperties(el, {
      duration: { get: () => mine?.seconds ?? NaN },
      currentTime: { get: () => (mine ? Math.min(mine.seconds, (film.now - mine.from) / 1000) : 0) },
    });
    el.play = () => {
      const start = decode(url).then((sound) => {
        mine = { id, el, from: film.now, seconds: sound.duration, rate: sound.sampleRate, samples: sound.getChannelData(0) };
        speaking = mine;
        film.heard.push({ on: true, id, url: named.get(url) || url, seconds: sound.duration });
      });
      hold(start);
      return start;
    };
    el.pause = () => {
      if (speaking?.id !== id) return;
      film.heard.push({ off: true, id });
      speaking = null;
    };
    return el;
  };
  AnalyserNode.prototype.getByteTimeDomainData = function wave(into) {
    into.fill(128);
    if (!speaking) return;
    const at = Math.floor(((film.now - speaking.from) / 1000) * speaking.rate);
    for (let i = 0; i < into.length; i++) into[i] = 128 + 127 * (speaking.samples[at + i] || 0);
  };
  const startSound = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function start(...args) {
    film.heard.push({ cue: true, seconds: this.buffer?.duration || 0 });
    return startSound.apply(this, args);
  };

  // --- typing: the recording fills a box at once, the film types it ---
  for (const type of [HTMLTextAreaElement, HTMLInputElement]) {
    const own = Object.getOwnPropertyDescriptor(type.prototype, 'value');
    Object.defineProperty(type.prototype, 'value', {
      ...own,
      set(text) {
        if (!film.typing && text && film.hold && new Error().stack.includes('demo.js')) {
          film.wanted.set(this, text);
          return;
        }
        own.set.call(this, text);
      },
    });
    type.prototype.filmSet = own.set;
  }
  /** Types into a box: `keep` letters stay as they are at the start and `end` letters at the end. */
  film.type = (selector, text, ms) => {
    const box = document.querySelector(selector);
    const all = text ?? film.wanted.get(box) ?? box.value;
    film.wanted.delete(box);
    const old = box.value;
    let keep = 0;
    while (keep < old.length && old[keep] === all[keep]) keep++;
    let tail = 0;
    while (tail < Math.min(old.length, all.length) - keep && old.at(-1 - tail) === all.at(-1 - tail)) tail++;
    box.focus({ preventScroll: true });
    film.typing = { box, all, keep, tail, from: film.now, ms };
    return all.length - keep - tail;
  };
  const typeOn = () => {
    const { box, all, keep, tail, from, ms } = film.typing;
    const part = Math.min(1, (film.now - from) / ms);
    const middle = all.slice(keep, all.length - tail);
    const text = all.slice(0, keep) + middle.slice(0, Math.ceil(middle.length * part)) + all.slice(all.length - tail);
    if (box.value !== text) {
      box.filmSet(text);
      box.dispatchEvent(new Event('input', { bubbles: true }));
      if (box.scrollHeight > box.clientHeight && !tail) box.scrollTop = box.scrollHeight;
    }
    if (part === 1) {
      box.dispatchEvent(new Event('change', { bubbles: true }));
      film.typing = null;
    }
  };

  // --- the pointer ---
  const arrow = () => {
    if (film.arrow?.isConnected) return film.arrow;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', 'M4 2 L4 20 L9 15.5 L12.2 22.5 L15.4 21 L12.2 14.2 L19 14 Z');
    path.setAttribute('fill', '#fff');
    path.setAttribute('stroke', '#12152a');
    path.setAttribute('stroke-width', '1.6');
    svg.append(path);
    Object.assign(svg.style, { position: 'fixed', left: 0, top: 0, width: '34px', height: '34px', zIndex: 99, pointerEvents: 'none' });
    document.documentElement.append(svg);
    film.arrow = svg;
    return svg;
  };
  const ease = (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2);
  film.point = (x, y, ms) => {
    film.pointer.from = { x: film.pointer.x, y: film.pointer.y, at: film.now, ms, to: { x, y } };
  };
  film.press = () => {
    film.pointer.pressed = film.now;
  };
  film.showPointer = (on) => {
    arrow().style.opacity = on ? 1 : 0;
  };
  const movePointer = () => {
    const { pointer } = film;
    if (pointer.from) {
      const { x, y, at, ms, to } = pointer.from;
      const part = ease(Math.min(1, (film.now - at) / ms));
      pointer.x = x + (to.x - x) * part;
      pointer.y = y + (to.y - y) * part;
      if (part === 1) pointer.from = null;
    }
    const since = film.now - (pointer.pressed ?? -1e9);
    const size = since < 240 ? 1 - 0.22 * Math.sin((since / 240) * Math.PI) : 1;
    arrow().style.transform = `translate(${pointer.x - 5}px, ${pointer.y - 3}px) scale(${size})`;
    arrow().style.transformOrigin = '5px 3px';
  };

  film.tick = async (now) => {
    film.now = now;
    while (waits.size) await Promise.all(waits);
    if (film.typing) typeOn();
    if (document.documentElement) movePointer();
    for (const video of [...videos]) {
      const at = (now - video.film.from) / 1000;
      if (at < video.duration - 0.02) await seek(video, at);
      else {
        videos.delete(video);
        video.dispatchEvent(new Event('ended'));
      }
    }
    if (speaking && now - speaking.from >= speaking.seconds * 1000) {
      const { el } = speaking;
      speaking = null;
      el.dispatchEvent(new Event('ended'));
    }
    for (const animation of document.getAnimations()) {
      if (!animations.has(animation)) {
        animation.pause();
        animations.set(animation, now);
      }
      const passed = now - animations.get(animation);
      if (passed >= animation.effect.getComputedTiming().endTime) animation.finish();
      else animation.currentTime = passed;
    }
    while (waits.size) await Promise.all(waits);
    return film.heard.splice(0);
  };
})();
