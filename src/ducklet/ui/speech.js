// How a line of the friend is cut up to be said, and when the friend says it is still thinking.

import { waiting } from './strings-session.js';

export const THINK_ALOUD = waiting.thinkAloud;
export const THINK_AFTER_MS = 2500; // silence after the opener before the friend says it is thinking
export const THINK_BEFORE_JUDGED_MS = 5000; // a judgement this slow gets the words before it is in
export const THINK_NO_OPENER_MS = 600; // judged, no opener: a beat, then the words

const CHINESE = /[\u4e00-\u9fff]/;
const glue = (before) => (/[\u4e00-\u9fff]$/.test(before) ? '' : ' '); // no space after a Chinese character

/** A line cut into sentences to be voiced one by one. A piece too short to sound natural on its own ("Oh."
 *  "Wait,") stays with the next one. A pure function. */
export function sentences(text, shortest = CHINESE.test(text || '') ? 6 : 16) {
  // cut after an end mark (and a closing quote or bracket): at the space after it, or right after a Chinese one
  const pieces = String(text || '')
    .trim()
    .split(/(?<=[.?!。？！]+["'”’)]*)\s+|(?<=[。？！]+["'”’)]*)(?=\S)/)
    .filter(Boolean);
  const out = [];
  let carry = '';
  for (const piece of pieces) {
    carry = carry ? carry + glue(carry) + piece : piece;
    if (carry.trim().length < shortest) continue;
    out.push(carry.trim());
    carry = '';
  }
  const rest = carry.trim();
  if (!rest) return out;
  if (!out.length) return [rest];
  const last = out.at(-1);
  out[out.length - 1] = last + glue(last) + rest;
  return out;
}
