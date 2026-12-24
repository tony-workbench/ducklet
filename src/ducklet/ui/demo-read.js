// Whether what the friend says on the page has been read and heard. The recorded demo changes the program by itself,
// which clears the result and the line, so it waits for this.
//
// The time to read starts when the line is really on the screen, not when it was sent there: a slow computer may need
// seconds for a frame, and a hidden tab draws none. The friend finishes speaking too, but a sound that hangs or never
// ends holds nothing up for long.

import { voicesPlaying } from './voice-count.js';

const LOOK_MS = 250;
const LATE_MS = 10000; // a voice may start this late and still be waited for

let shown = ''; // what is to be read now
let since = 0; // when it was on the screen; 0 while it is not yet
let turn = 0;

/** How long a line takes to hear. A number is read out digit by digit. */
const hearing = (line) =>
  1500 + 360 * (line.match(/[A-Za-z']+/g) || []).length + 330 * (line.match(/\d/g) || []).length;

/** Something new is coming to the page. `then` runs once it is on the screen: the first frame after now draws it, and
 *  the one after that comes when it has been drawn. */
export function startReading(then) {
  turn += 1;
  since = 0;
  const my = turn;
  const drawn = () => {
    if (my !== turn) return;
    since = performance.now();
    then();
  };
  requestAnimationFrame(() => requestAnimationFrame(drawn));
}

/** Tells what is on the page now; when that is new, the time starts again. */
export function nowShown(text, then) {
  if (text === shown) return;
  shown = text;
  startReading(then);
}

/** How many milliseconds until it is worth asking again, or 0 when `line` has been read and heard. */
export function stillReading(line) {
  if (!since) return LOOK_MS;
  const passed = performance.now() - since;
  const needs = hearing(line);
  if (passed < needs) return needs - passed;
  return voicesPlaying() && passed < 2 * needs + LATE_MS ? LOOK_MS : 0;
}
