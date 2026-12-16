// The friend on screen: one sprite at a time, a motion clip now and then, and while the voice plays a talking
// clip, or a moving mouth where clips are off.
// Sprites and clips share one box, so a swap never moves the character.

import { h, reducedMotion } from './dom.js';
import { voicePlays } from './sounds.js';

let audioContext = null;

// The talking clips for each mood: they loop for as long as the voice plays. Their mouths move but do not
// follow the words.
// A long line strings several of them together, each a different action, so the friend does not repeat one
// movement while speaking.
const TALK = {
  curious: ['talk-curious', 'talk-curious2', 'talk-curious3', 'talk-curious4', 'talk-curious5'],
  confused: ['talk-confused', 'talk-confused2', 'talk-confused3'],
  thinking: ['talk-thinking', 'talk-thinking2'],
  warm: ['talk-warm', 'talk-warm2', 'talk-warm3'],
};
// Clips that play on their own while the friend rests on a mood. Thinking takes turns between two clips for
// as long as the answer takes; sorry plays once.
const AMBIENT = { thinking: { clips: ['thinking', 'thinking2'], loop: true }, sorry: { clips: ['sorry'], loop: false } };
// Every clip starts and ends on its sprite's pose, so a clip can repeat without a jump. A clip that is cut
// short (the answer came early, the voice ended) fades to the sprite: see .friend-clip in app.css.

/** `onVoice`, when given, is called with the loudness of the friend's voice (0 to 1) on every frame while it
 *  plays, and with null when it has ended: the page draws its speaking mark from it. */
export function createFriend(id, { mood = 'listening', onVoice = null, card = false } = {}) {
  const root = h('div', { class: 'friend', data: { friend: id } });
  const sprites = new Map();
  const clips = new Map();
  let base = mood;       // the sprite the friend rests on
  let wanted = null;     // the sprite asked for last
  let shown = null;
  let clipRun = 0;
  let playing = false;
  let playingKind = '';  // 'talk' or 'ambient' for the clips this file starts on its own, else ''
  let talking = false;
  let idling = false;
  let blinkTimer = 0;
  let idleTimer = 0;
  let voice = null;
  const talkOrder = new Map();  // per mood: its talking clips in a shuffled order, and how far through them

  /** The next talking clip for a mood: every clip of the mood once, in a new order each round, and never the
   *  same clip twice in a row. `peek` names it without using it up. */
  function nextTalk(mood, peek = false) {
    const pool = TALK[mood] || TALK.warm;
    let turn = talkOrder.get(pool);
    if (!turn || turn.at >= turn.list.length) {
      const last = turn?.list[turn.list.length - 1];
      const list = [...pool].sort(() => Math.random() - 0.5);
      if (list.length > 1 && list[0] === last) list.push(list.shift());
      turn = { list, at: 0 };
      talkOrder.set(pool, turn);
    }
    return peek ? turn.list[turn.at] : turn.list[turn.at++];
  }

  function sprite(name) {
    if (!sprites.has(name)) {
      const img = h('img', { class: 'friend-img', alt: '', src: `assets/${id}/${card && name === 'listening' ? 'card' : name}.webp`, draggable: 'false' });
      sprites.set(name, img);
      root.append(img);
    }
    return sprites.get(name);
  }

  function show(name) {
    wanted = name;
    const img = sprite(name);
    const swap = () => {
      if (wanted !== name || shown === img) return;
      img.classList.add('on');
      shown?.classList.remove('on');
      shown = img;
    };
    if (img.complete && img.naturalWidth) swap();
    else img.decode().then(swap, () => {});
  }

  function clip(name) {
    if (!clips.has(name)) {
      const video = h('video', { class: 'friend-clip', src: `assets/${id}/${name}.mp4`, preload: 'auto', playsinline: '', muted: true });
      video.muted = true;
      clips.set(name, video);
      root.append(video);
    }
    return clips.get(name);
  }

  function stopClip() {
    clipRun += 1;
    playing = false;
    playingKind = '';
    for (const video of clips.values()) {
      video.classList.remove('on');
      video.pause();
    }
  }

  /** Plays a clip once over the sprite. Resolves true when it ends, false when clips are off or it cannot
   *  play, and null when another clip took its place. */
  function play(name, kind = '') {
    if (!name || reducedMotion() || !root.isConnected) return Promise.resolve(false);
    stopClip();
    const run = clipRun;
    const video = clip(name);
    playing = true;
    playingKind = kind;
    return new Promise((resolve) => {
      let timer = 0;
      const end = (ok) => {
        clearTimeout(timer);
        video.removeEventListener('playing', onPlaying);
        video.removeEventListener('ended', onEnded);
        video.removeEventListener('error', onError);
        if (run === clipRun) {
          video.classList.remove('on');
          playing = false;
          playingKind = '';
          resolve(ok);
        } else {
          resolve(null);
        }
      };
      const onPlaying = () => { if (run === clipRun) video.classList.add('on'); };
      const onEnded = () => end(true);
      const onError = () => end(false);
      video.addEventListener('playing', onPlaying);
      video.addEventListener('ended', onEnded);
      video.addEventListener('error', onError);
      timer = setTimeout(() => end(false), 9000);
      try { video.currentTime = 0; } catch { /* not loaded yet */ }
      video.play().catch(() => end(false));
    });
  }

  function setMood(name) {
    if (name !== base && playingKind === 'ambient') stopClip();
    base = name;
    if (!talking) show(name);
    ambient();
  }

  /** The clip that belongs to the resting mood, when nothing else is playing. It stops repeating when one
   *  cannot play: the sprite stays. */
  function ambient(turn = 0) {
    const own = AMBIENT[base];
    if (!own || playing || talking) return;
    const mood = base;
    play(own.clips[turn % own.clips.length], 'ambient').then((ended) => { if (ended && own.loop && base === mood) ambient(turn + 1); });
  }

  // waiting for the learner: a blink every few seconds, the idle clip now and then
  const resting = () => idling && base === 'listening' && !playing && !talking && root.isConnected && !reducedMotion();

  function blinkLater() {
    blinkTimer = setTimeout(() => {
      if (resting()) {
        show('blink');
        setTimeout(() => { if (wanted === 'blink') show(base); }, 150);
      }
      if (idling) blinkLater();
    }, 2600 + Math.random() * 2800);
  }

  function idleLater() {
    idleTimer = setTimeout(async () => {
      if (resting()) await play(Math.random() < 0.65 ? 'listen' : 'idle');
      if (idling) idleLater();
    }, 9000 + Math.random() * 9000);
  }

  function idle(on) {
    clearTimeout(blinkTimer);
    clearTimeout(idleTimer);
    idling = on;
    if (on) {
      sprite('blink');
      blinkLater();
      idleLater();
    }
  }

  function quiet() {
    if (!voice) return;
    voice.stop();
    voice = null;
  }

  /** Plays the voice. While it plays, a talking clip for `mood` loops once any other clip has ended; under
   *  the clip, and where clips are off, the mouth moves with the sound level, at most 8 times a second.
   *  Resolves when the voice has ended or was stopped, so another friend can wait for their turn to speak. */
  function say(blob, mood = base) {
    quiet();
    let over = () => {};
    const ended = new Promise((resolve) => { over = resolve; });
    if (playingKind === 'ambient') stopClip();
    let clipsWork = true;  // false once a talking clip could not play: the moving mouth carries the rest
    const made = typeof blob !== 'string';  // a URL plays a line still being made (api.js voice)
    const url = made ? URL.createObjectURL(blob) : blob;
    const audio = new Audio(url);
    let frame = 0;
    let last = 0;
    let open = false;
    let level = () => 0.1;
    try {
      audioContext = audioContext || new AudioContext();
      audioContext.resume();
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 512;
      const samples = new Uint8Array(analyser.fftSize);
      audioContext.createMediaElementSource(audio).connect(analyser).connect(audioContext.destination);
      level = () => {
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (const v of samples) sum += (v - 128) * (v - 128);
        return Math.sqrt(sum / samples.length) / 128;
      };
    } catch { /* no analyser: the mouth just opens and closes */ }
    const tick = (now) => {
      frame = requestAnimationFrame(tick);
      onVoice?.(level());
      if (now - last < 125) return;
      last = now;
      const loud = level();
      open = loud > 0.045 && !(open && loud < 0.12);
      show(open ? 'talk' : base);
      const left = audio.duration - audio.currentTime;
      if (clipsWork && !playing && !(left < 1.5)) {
        play(nextTalk(mood), 'talk').then((ended) => { if (ended === false) clipsWork = false; });
        if (!reducedMotion()) clip(nextTalk(mood, true));  // load the one after it now, so it starts without a wait
      }
    };
    const stop = () => {
      cancelAnimationFrame(frame);
      audio.pause();
      if (made) URL.revokeObjectURL(url);
      talking = false;
      voicePlays(false);
      onVoice?.(null);
      if (playingKind === 'talk') stopClip();
      show(base);
      ambient();
      over();
    };
    voice = { stop };
    voicePlays(true);
    audio.addEventListener('ended', () => { if (voice && voice.stop === stop) quiet(); });
    audio.addEventListener('error', () => { if (voice && voice.stop === stop) quiet(); });
    sprite('talk');
    audio.play().then(() => {
      if (!voice || voice.stop !== stop) return;
      talking = true;
      frame = requestAnimationFrame(tick);
    }, () => { if (voice && voice.stop === stop) quiet(); });
    return ended;
  }

  /** A listening reaction while the learner talks: the listen clip, a blink with a tilt of the head. False
   *  while the friend's own voice plays; with reduced motion, or during another clip, nothing new moves. */
  function react() {
    if (voice || !root.isConnected) return false;
    if (!playing && !reducedMotion()) play('listen');
    return true;
  }

  function warm(names) {
    if (!reducedMotion()) names.forEach(clip);
  }

  function destroy() {
    idle(false);
    quiet();
    stopClip();
  }

  show(mood);
  return { el: root, id, setMood, play, stop: stopClip, idle, say, quiet, warm, destroy, react, speaking: () => !!voice };
}
