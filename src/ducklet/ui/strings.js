// Every word the page shows, in English. This file holds the ones any screen may need, and the first two
// screens; strings-code.js, strings-session.js and strings-more.js hold those of the screens loaded later.

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export const common = {
  app: 'Ducklet',
  title: 'Ducklet: learn to program by explaining it to a friend',
  titled: (heading) => `${heading} · Ducklet`,
  loading: 'Loading',
  yourFriend: 'Your friend',
  tryAgain: 'Try again',
  back: 'Back to problems',
  close: 'Close',
  send: 'Send',
  sending: 'Sending…',
  sent: 'Sent',
  comesNext: 'Next in line…',
  sayNext: (text) => `Sent next: “${text}”`,
  tooLong: (extra) => `That is ${count(extra, 'character')} too long. Shorten it, then send it again.`,
  somethingWrong: 'Something went wrong.',
  notLoaded: 'That did not load',
  down: { title: 'Ducklet is not answering', hint: 'Start it with “ducklet serve”, then try again.' },
  offline: { title: 'The recording did not load', hint: 'Check your connection, then try again.' },
  locked: { title: 'This page is locked', hint: 'Open the address that “ducklet serve” printed in your terminal.' },
  slow: 'That took too long. Try again.',
  badAnswer: 'The answer could not be read. Reload the page.',
  thinking: (who) => `${who} is thinking`,
  reviewCards: 'Review cards',
  more: 'More below',
};

export const pick = {
  title: 'Who do you want to study with?',
  lead: 'Your friend helps you write it yourself.',
  go: (who) => `Study with ${who}`,
  saving: 'Saving…',
};

export const home = {
  start: 'Start',
  next: (who) => `Next with ${who}`,
  ask: (who) => `What will you code with ${who}?`,
  practice: (title) => `Practice · the same idea as ${title}`,
  practiceOwed: (title) => `Practice · ${title} counts after this one`,
  practiceMore: (n) => `${count(n, 'more practice problem')} after it`,
  practiceLater: (title, day) => `Next practice, ${title}: ${day}`,
  due: (n) => `${count(n, 'card')} to review today`,
  unread: (n) => `The saved work on ${count(n, 'problem')} could not be read, so your progress here is not complete.`,
  empty: 'No problems yet. Add your own code to start.',
  path: 'After that',
  pathDone: 'All solved',
  solved: 'Solved',
  more: (n) => `More problems (${n})`,
  mine: 'My lessons',
  passed: 'Tests pass',
  owesBoth: 'Counts after you explain it and do one practice',
  owesExplain: 'Counts after you explain it',
  owesPractice: 'Counts after one practice',
  add: 'Add your own code',
  skills: 'Skill map',
};
