// Sound without a loudspeaker and without a microphone, for every page that a check or a script opens (pagekit.py).
//
// Whoever works at this computer hears nothing, and nobody listens in. A sound element loads its real file and reports
// play, timeupdate, pause and ended at the true times, but never plays. Web Audio runs in a context that is not drawn, so
// files decode and notes can be planned. The microphone says no, or is the stand-in that fakeMicrophone() makes.

(() => {
  const NO_PRESS_NEEDED = false; // pagekit.py sets it, like the browser's own rule for sound before any press
  const TICK_MS = 50;
  const RATE = 16000;
  const seconds = () => performance.now() / 1000;
  const refused = (name) => new DOMException('a stand-in', name);

  // --- sound elements ---------------------------------------------------------------------------------------------

  const lines = new WeakMap();
  const lineOf = (el) => {
    if (!lines.has(el)) {
      lines.set(el, { at: 0, since: 0, on: false, over: false, timer: 0, told: 0, drop: null });
      el.addEventListener('emptied', () => Object.assign(halt(el), { at: 0, over: false }));
    }
    return lines.get(el);
  };
  const position = (line) => line.at + (line.on ? seconds() - line.since : 0);
  /** A file that is still being made has no length until all of it is here. */
  const lengthOf = (el) => {
    if (Number.isFinite(el.duration)) return el.duration;
    const { buffered, networkState } = el;
    return networkState === HTMLMediaElement.NETWORK_IDLE && buffered.length ? buffered.end(buffered.length - 1) : Infinity;
  };
  const tell = (el, ...types) => types.forEach((type) => el.dispatchEvent(new Event(type)));

  function halt(el) {
    const line = lines.get(el);
    line.at = position(line);
    line.on = false;
    clearInterval(line.timer);
    line.drop?.();
    line.drop = null;
    return line;
  }

  function tick(el) {
    const line = lineOf(el);
    const length = lengthOf(el);
    if (position(line) >= length) {
      Object.assign(halt(el), { at: length, over: true });
      tell(el, 'timeupdate', 'pause', 'ended');
    } else if (seconds() - line.told > 0.25) {
      line.told = seconds();
      tell(el, 'timeupdate');
    }
  }

  function begin(el) {
    const line = lineOf(el);
    line.drop = null;
    if (line.on) return;
    if (line.over) Object.assign(line, { at: 0, over: false });
    Object.assign(line, { on: true, since: seconds(), timer: setInterval(tick, TICK_MS, el) });
    tell(el, 'play', 'playing');
  }

  const { play, pause } = HTMLMediaElement.prototype;
  HTMLMediaElement.prototype.play = function () {
    if (!(this instanceof HTMLAudioElement)) {
      this.muted = true;
      return play.call(this);
    }
    if (this.error) return Promise.reject(refused('NotSupportedError'));
    if (!NO_PRESS_NEEDED && navigator.userActivation?.hasBeenActive === false) {
      return Promise.reject(refused('NotAllowedError'));
    }
    const line = lineOf(this);
    return new Promise((done, no) => {
      const start = () => {
        begin(this);
        done();
      };
      if (this.readyState >= HTMLMediaElement.HAVE_METADATA) return start();
      const until = new AbortController();
      const once = (type, work) => this.addEventListener(type, work, { once: true, signal: until.signal });
      once('loadedmetadata', () => {
        until.abort();
        start();
      });
      once('error', () => {
        until.abort();
        no(refused('NotSupportedError'));
      });
      line.drop = () => {
        until.abort();
        no(refused('AbortError'));
      };
      return null;
    });
  };
  HTMLMediaElement.prototype.pause = function () {
    if (!(this instanceof HTMLAudioElement)) return pause.call(this);
    const { on, drop } = lineOf(this);
    halt(this);
    if (on || drop) tell(this, 'pause'); // also for a sound that was still loading
    return undefined;
  };
  Object.defineProperties(HTMLAudioElement.prototype, {
    currentTime: {
      get() {
        return Math.min(position(lineOf(this)), lengthOf(this));
      },
      set(at) {
        Object.assign(lineOf(this), { at, since: seconds(), over: false });
        tell(this, 'seeking', 'seeked');
      },
    },
    paused: { get() { return !lineOf(this).on; } },
    ended: { get() { return lineOf(this).over; } },
  });

  // --- Web Audio --------------------------------------------------------------------------------------------------

  /** A source tells when it has ended, which a context that is not drawn never does. */
  function timed(context, node) {
    const { start, stop } = node;
    let timer = 0;
    const endIn = (left) => {
      clearTimeout(timer);
      timer = setTimeout(() => node.dispatchEvent(new Event('ended')), Math.max(0, left) * 1000);
    };
    const until = (when) => Math.max(0, when - context.currentTime);
    node.start = (when = 0, offset = 0, length = undefined) => {
      start.call(node, when, ...(node.buffer ? [offset, ...(length === undefined ? [] : [length])] : []));
      if (node.buffer && !node.loop) endIn(until(when) + (length ?? node.buffer.duration - offset));
    };
    node.stop = (when = 0) => {
      stop.call(node, when);
      endIn(until(when));
    };
    return node;
  }

  /** What an analyser reads of a source: its loudness now, as a tone. */
  function heardFrom(context, loudness) {
    const node = context.createGain();
    const { connect } = node;
    node.connect = (to, ...rest) => {
      to.sources?.push(loudness);
      return connect.call(node, to, ...rest);
    };
    return node;
  }

  class SilentContext extends OfflineAudioContext {
    #began = seconds();
    #state = 'running';
    constructor() {
      super(1, 44100, 44100);
    }
    get currentTime() {
      return seconds() - this.#began;
    }
    get state() {
      return this.#state;
    }
    async resume() {
      this.#state = 'running';
    }
    async suspend() {
      this.#state = 'suspended';
    }
    async close() {
      this.#state = 'closed';
    }
    createBufferSource() {
      return timed(this, super.createBufferSource());
    }
    createOscillator() {
      return timed(this, super.createOscillator());
    }
    createMediaElementSource(el) {
      const beeps = () => (Math.floor(position(lineOf(el)) / 0.15) % 2 ? 0 : 0.5);
      return heardFrom(this, () => (lineOf(el).on ? beeps() : 0));
    }
    createMediaStreamSource(stream) {
      return heardFrom(this, () => stream.loudness(seconds()));
    }
    createAnalyser() {
      const node = super.createAnalyser();
      node.sources = [];
      const wave = (i) => Math.max(0, ...node.sources.map((loudness) => loudness())) * Math.sin(i / 11);
      node.getFloatTimeDomainData = (out) => out.forEach((_, i) => (out[i] = wave(i)));
      node.getByteTimeDomainData = (out) => out.forEach((_, i) => (out[i] = 128 + Math.round(127 * wave(i))));
      return node;
    }
  }
  window.AudioContext = SilentContext;
  window.webkitAudioContext = SilentContext;

  // --- the microphone ---------------------------------------------------------------------------------------------

  const refuse = async () => {
    throw refused('NotAllowedError');
  };
  if (navigator.mediaDevices) {
    Object.assign(navigator.mediaDevices, { getUserMedia: refuse, getDisplayMedia: refuse, enumerateDevices: async () => [] });
  }
  for (const name of ['SpeechRecognition', 'webkitSpeechRecognition', 'speechSynthesis']) {
    Object.defineProperty(window, name, { value: undefined, configurable: true });
  }

  /** From now on the microphone gives `parts` ([seconds, sound or silence]) from the moment it is asked for. */
  window.fakeMicrophone = (parts) => {
    navigator.mediaDevices.getUserMedia = async () => {
      const began = seconds();
      const track = { kind: 'audio', readyState: 'live', stop: () => Object.assign(track, { readyState: 'ended' }) };
      const loudness = (now) => {
        let left = now - began;
        const part = parts.find(([length]) => (left -= length) < 0);
        return track.readyState === 'live' && part?.[1] ? 0.3 : 0;
      };
      return { loudness, getTracks: () => [track], getAudioTracks: () => [track] };
    };
  };

  /** What was recorded, as a WAV file. */
  function wav(stream, from, to) {
    const count = Math.round((to - from) * RATE);
    const view = new DataView(new ArrayBuffer(44 + 2 * count));
    const word = (at, text) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
    word(0, 'RIFF');
    view.setUint32(4, 36 + 2 * count, true);
    word(8, 'WAVEfmt ');
    [16, 0x10001, RATE, 2 * RATE, 0x100002].forEach((value, i) => view.setUint32(16 + 4 * i, value, true));
    word(36, 'data');
    view.setUint32(40, 2 * count, true);
    for (let i = 0; i < count; i += 1) {
      view.setInt16(44 + 2 * i, 32767 * stream.loudness(from + i / RATE) * Math.sin(i / 11), true);
    }
    return new Blob([view], { type: 'audio/wav' });
  }

  window.MediaRecorder = class extends EventTarget {
    state = 'inactive';
    mimeType = 'audio/wav';
    constructor(stream) {
      super();
      this.stream = stream;
    }
    start() {
      this.state = 'recording';
      this.from = seconds();
    }
    stop() {
      if (this.state === 'inactive') return;
      this.state = 'inactive';
      const data = wav(this.stream, this.from, seconds());
      setTimeout(() => {
        this.dispatchEvent(Object.assign(new Event('dataavailable'), { data }));
        this.dispatchEvent(new Event('stop'));
      });
    }
  };
})();
