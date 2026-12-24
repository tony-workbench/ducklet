// How many lines of a friend can be heard right now. It stands between the voice (friend-voice.js), which every
// screen with a friend loads, and the page's own sounds (sounds.js), which only some do.

let playing = 0;
let hears = () => {};

export const voicesPlaying = () => playing;

/** The friend's voice starts (true) or has ended (false). */
export function voicePlays(on) {
  playing = Math.max(0, playing + (on ? 1 : -1));
  hears(on);
}

/** `work(on)` runs each time a voice starts or ends. */
export const whenVoicePlays = (work) => {
  hears = work;
};
