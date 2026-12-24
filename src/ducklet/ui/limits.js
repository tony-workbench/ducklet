// The limits the page shares with the server (src/ducklet/limits.py). A test compares the two files.

export const MAX_MESSAGE = 4000; // characters of one explanation
export const MAX_HELP_MESSAGE = 500; // of a message to the friend while coding
export const MAX_PLAN = 3000;
export const MAX_CODE = 20000;
export const MAX_ANSWER_TEXT = 200; // of an answer worked out by hand, or a guess about a value
export const MAX_WORKING = 500; // of how it was worked out, or a prediction while tracing
export const MAX_TITLE = 80;
export const MAX_PROBLEM = 4000;
export const SHORTEST_PAUSE_MS = 300; // a shorter silence is not a pause

/** How many characters a text is over a limit, 0 when it fits. Counted as the server counts: by code point. */
export const over = (text, max) => Math.max(0, [...String(text || '')].length - max);
