// The friend on screen: one sprite at a time, a motion clip now and then, and while the voice plays a talking
// clip, or a moving mouth where clips are off. Sprites and clips share one box, so a swap never moves the
// character. Every clip starts and ends on its sprite's pose; one that is cut short fades to it (friend.css).

import { h, reducedMotion } from './dom.js';
import { Clips } from './friend-clips.js';
import { playVoice } from './friend-voice.js';

// The talking clips for each mood: they loop for as long as the voice plays. Their mouths move but do not follow
// the words. A long line strings several together, so the friend does not repeat one movement while speaking.
const TALK = {
  curious: ['talk-curious', 'talk-curious2', 'talk-curious3', 'talk-curious4', 'talk-curious5'],
  confused: ['talk-confused', 'talk-confused2', 'talk-confused3'],
  thinking: ['talk-thinking', 'talk-thinking2'],
  warm: ['talk-warm', 'talk-warm2', 'talk-warm3'],
};
// Clips that play on their own while the friend rests on a mood. Thinking takes turns between two clips for as
// long as the answer takes; sorry plays once.
const AMBIENT = {
  thinking: { clips: ['thinking', 'thinking2'], loop: true },
  sorry: { clips: ['sorry'], loop: false },
};
const CARD_SIZES = '(max-width: 820px) 32vw, 20vw'; // the width of one of the five on the pick screen
const BLINK_MS = 150;
const MOUTH_MS = 125; // the mouth changes at most 8 times a second
const LAST_CLIP_S = 1.5; // a voice this close to its end gets no new talking clip

/** The talking clips of a mood in turn: each once, in a new order every round, never the same twice in a row. */
export function talkOrder() {
  const turns = new Map();
  return function next(mood, peek = false) {
    const pool = TALK[mood] || TALK.warm;
    let turn = turns.get(pool);
    if (!turn || turn.at >= turn.list.length) {
      const last = turn?.list.at(-1);
      const list = [...pool].sort(() => Math.random() - 0.5);
      if (list.length > 1 && list[0] === last) list.push(list.shift());
      turn = { list, at: 0 };
      turns.set(pool, turn);
    }
    return peek ? turn.list[turn.at] : turn.list[turn.at++];
  };
}

/** The friend's still pictures: the next one is swapped in only once it is decoded. */
function createSprites(root, id, card) {
  const pictures = new Map();
  let shown = null;
  const sprites = {
    wanted: '',
    load(name) {
      if (!pictures.has(name)) {
        const small = card && name === 'listening';
        const file = small ? 'card' : name;
        const img = h('img', {
          class: 'friend-img',
          alt: '',
          srcset: small ? `assets/cards/${id}.webp 280w, assets/${id}/card.webp 480w` : null,
          sizes: small ? CARD_SIZES : null,
          src: `assets/${id}/${file}.webp`,
          draggable: 'false',
          decoding: 'async',
        });
        pictures.set(name, img);
        root.append(img);
      }
      return pictures.get(name);
    },
    show(name) {
      sprites.wanted = name;
      const img = sprites.load(name);
      const swap = () => {
        if (sprites.wanted !== name || shown === img) return;
        img.classList.add('on');
        shown?.classList.remove('on');
        shown = img;
      };
      if (img.complete && img.naturalWidth) swap();
      else img.decode().then(swap, () => img.addEventListener('load', swap, { once: true })); // retry.js asks again
    },
  };
  return sprites;
}

/** Waiting for the learner: a blink every few seconds, the idle clip now and then. */
function createIdle(resting, blink, move) {
  let on = false;
  let blinkTimer = 0;
  let moveTimer = 0;
  const blinkLater = () => {
    blinkTimer = setTimeout(
      () => {
        if (resting()) blink();
        if (on) blinkLater();
      },
      2600 + Math.random() * 2800,
    );
  };
  const moveLater = () => {
    moveTimer = setTimeout(
      async () => {
        if (resting()) await move();
        if (on) moveLater();
      },
      9000 + Math.random() * 9000,
    );
  };
  return (wanted) => {
    clearTimeout(blinkTimer);
    clearTimeout(moveTimer);
    on = wanted;
    if (!on) return;
    blinkLater();
    moveLater();
  };
}

/** `f` is the friend's state: `base` the mood they rest on, `voice` the line being said, `talking` while it can be
 *  heard, `idling` while they wait. */
function speaking(f, onVoice) {
  const { clips, sprites } = f;
  const order = talkOrder();

  function talk(mood, state) {
    clips.play(order(mood), 'talk').then((why) => {
      // a clip the browser will not play at all: the moving mouth carries the rest of the line
      if (why === 'refused' || why === 'error' || why === 'off') state.clips = false;
    });
    clips.warm([order(mood, true)]); // the one after it, so it starts without a wait
  }

  function finish() {
    f.voice = null;
    f.talking = false;
    onVoice?.(null);
    if (clips.kind === 'talk') clips.stop();
    sprites.show(f.base);
    f.ambient();
  }

  function quiet() {
    const line = f.voice;
    if (!line) return;
    finish();
    line.stop();
  }

  /** Plays the voice. While it plays a talking clip for `mood` loops once any other clip has ended; under the clip,
   *  and where clips are off, the mouth moves with the sound level. Resolves when the voice is over. */
  async function say(source, mood = f.base) {
    quiet();
    if (clips.kind === 'ambient') clips.stop();
    sprites.load('talk');
    const state = { clips: !reducedMotion(), open: false, last: 0 };
    const mine = playVoice(source, {
      onStart: () => {
        f.talking = true;
      },
      onFrame: (now, loud, left) => {
        onVoice?.(loud);
        if (now - state.last < MOUTH_MS) return;
        state.last = now;
        state.open = loud > 0.045 && !(state.open && loud < 0.12);
        if (!reducedMotion()) sprites.show(state.open ? 'talk' : f.base);
        if (state.clips && !clips.kind && !(left < LAST_CLIP_S)) talk(mood, state);
      },
    });
    f.voice = mine;
    const why = await mine.ended;
    if (f.voice === mine) finish();
    return why;
  }
  return { say, quiet };
}

/** `onVoice`, when given, is called with the loudness of the friend's voice (0 to 1) on every frame while it
 *  plays, and with null when it has ended: the page draws its speaking mark from it. */
export function createFriend(id, { mood = 'listening', onVoice = null, card = false } = {}) {
  const root = h('div', { class: 'friend', data: { friend: id } });
  const sprites = createSprites(root, id, card);
  const clips = new Clips(root, id);
  const f = { base: mood, voice: null, talking: false, idling: false, clips, sprites };

  /** The clip that belongs to the resting mood, when nothing else is playing. It stops repeating when one cannot
   *  play: the sprite stays. */
  f.ambient = (turn = 0) => {
    const own = AMBIENT[f.base];
    if (!own || clips.kind || f.voice) return;
    const at = f.base;
    clips.play(own.clips[turn % own.clips.length], 'ambient').then((why) => {
      if (why === 'ended' && own.loop && f.base === at) f.ambient(turn + 1);
    });
  };
  const resting = () =>
    f.idling && f.base === 'listening' && !clips.kind && !f.voice && root.isConnected && !reducedMotion();
  const idle = createIdle(
    resting,
    () => {
      sprites.show('blink');
      setTimeout(() => sprites.wanted === 'blink' && sprites.show(f.base), BLINK_MS);
    },
    () => clips.play(Math.random() < 0.65 ? 'listen' : 'idle'),
  );
  const { say, quiet } = speaking(f, onVoice);

  sprites.show(mood);
  return {
    el: root,
    id,
    say,
    quiet,
    setMood(name) {
      if (name !== f.base && clips.kind === 'ambient') clips.stop();
      f.base = name;
      if (!f.talking) sprites.show(name);
      f.ambient();
    },
    play: (name) => clips.play(name),
    stop: () => clips.stop(),
    warm: (names) => clips.warm(names),
    idle(on) {
      f.idling = on;
      if (on) sprites.load('blink');
      idle(on);
    },
    /** A listening reaction while the learner talks. False while the friend's own voice plays; with reduced
     *  motion, or during another clip, nothing new moves. */
    react() {
      if (f.voice || !root.isConnected) return false;
      if (!clips.kind) clips.play('listen');
      return true;
    },
    destroy() {
      idle(false);
      quiet();
      clips.destroy();
    },
    speaking: () => !!f.voice,
  };
}
