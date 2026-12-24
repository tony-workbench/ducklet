// The words of the Explain step and of the page after it (session*.js, summary*.js, replay.js).

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export const session = {
  missing: 'This session was not found',
  missingHint: 'It may have been removed. Pick a problem to start again.',
  placeholder: 'It starts at zero because…',
  explanation: 'Your explanation',
  answer: (who) => `Answer ${who}`,
  done: 'I’m done',
  finishing: 'Finishing…',
  asking: 'No answer yet. Asking again…',
  tooLate: 'The session was over before this could be sent.',
  see: 'See how it went',
  earlier: 'Earlier messages',
  you: 'You',
  steppedIn: (who, level) => `${who} stepped in with more help (${level} of 4).`,
  gets: (who, n, of) => `${who} gets ${n} of ${count(of, 'point')}`,
  review: 'review',
  turn: (n, of) => `turn ${n} of ${of}`,
  heldBack: (who) => `${who} held back a spoiler`,
};

/** What the friend says when the line is slow to come. The server makes the same words ahead in the friend's
 *  voice when a session starts (session.py THINK_ALOUD). */
export const waiting = {
  thinkAloud: ['Hmm, let me think.', 'Hold on, let me think about that.', 'Mm, give me a second.'],
};

export const points = {
  clear: 'got it',
  vague: 'still fuzzy',
  wrong: 'doesn’t add up',
  unseen: 'not heard yet',
  something: 'something you said',
  unnamed: 'A part of the lesson',
  helpUsed: (n) => `, help ${n} of 4 used`,
  about: 'About this point',
  adviceClear: 'Explained in your own words.',
  adviceVague: (who) => `Tell ${who} why, or give an example.`,
  adviceAsked: (who) => `${who}’s question is about this one. Think it through again.`,
  adviceWrong: 'Think this one through again.',
  adviceUnseen: 'You have not brought this up yet.',
};

export const hint = {
  section: (who) => `${who} shows you this part`,
  blanks: (who) => `${who} shows you a sentence with gaps`,
  told: (who) => `${who} reads you their notes`,
  other: (who) => `${who} shows you this`,
  away: 'Put away',
  gap: 'gap',
  yourWay: 'Now say it your way.',
};

export const mic = {
  hold: 'Hold to talk',
  listening: 'Listening',
  writing: 'Writing it down',
  ready: 'The microphone is ready. Hold the button and talk.',
  blocked: 'The microphone is blocked. Type instead.',
  nothing: 'Nothing heard. Hold the button a little longer.',
};

export const summary = {
  score: (n, of) => `${n} of ${of} explained on your own`,
  kicker: (title, review) => (review ? `${title} · review` : title),
  recap: 'Recap',
  readQuestion: 'Read the question',
  noCards: 'No cards this time.',
  made: (n) => `${count(n, 'card')} made`,
  backIn: (days) => `back in ${count(days, 'day')}`,
  hesitant: 'Hesitant',
  fluent: 'Fluent',
  hesitantWhy: (reason) => `Hesitant · ${reason}`,
  remove: 'Remove card',
  eachPart: 'Each part',
  recordingGone: 'Recording gone',
  youSaid: 'You said ',
  gotIt: 'Got it',
  toldFirst: 'Told, then got it',
  withHelp: 'Got it, with help',
  fuzzy: 'Still fuzzy',
  wrong: 'Doesn’t add up',
  unseen: 'Not heard yet',
  line: (n) => `line ${n}`,
  lines: (a, b) => `lines ${a}–${b}`,
  reread: (section) => `re-read “${section}”`,
  hintUsed: (n) => `hint ${n} of 4`,
  hints: 'Hints you got',
  helpLevel: (n) => `Help ${n} of 4`,
  startNext: (title) => `Start ${title}`,
  oneMore: 'One more like it, on your own',
  owed: (title) => `${title} counts once you solve this one without seeing an answer.`,
  sameIdea: 'The same idea on a new problem. Two more come back in two and seven days.',
};

export const replay = {
  play: 'Play what you said',
  stop: 'Stop',
  longPause: 'A long pause',
  tooMuch: 'Too much',
  gaveTooMuch: 'That gave too much',
  seconds: (ms) => `${(ms / 1000).toFixed(1)} s`,
};
