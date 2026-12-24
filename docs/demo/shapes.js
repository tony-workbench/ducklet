// What the page needs of each answer. An answer without it (a proxy's page, an older server) is refused in one
// place, api.js, instead of failing later in the middle of a screen.

const is = {
  text: (v) => typeof v === 'string',
  number: (v) => typeof v === 'number',
  yes: (v) => typeof v === 'boolean',
  list: Array.isArray,
  object: (v) => !!v && typeof v === 'object' && !Array.isArray(v),
};

const SESSION = { id: 'text', lesson: 'object', friend: 'text', line: 'object', map: 'list', log: 'list' };
const ATTEMPT = { id: 'text', title: 'text', friend: 'text', tests: 'list', help: 'list', step: 'text' };

const SETTINGS = { friends: 'object', ai: 'object' };

/** [method, route, the fields it must have]. The first row that fits counts. */
const SHAPES = [
  ['GET', /^\/lessons$/, { lessons: 'list', friends: 'object' }],
  ['GET', /^\/settings$/, SETTINGS],
  ['POST', /^\/settings$/, SETTINGS],
  ['POST', /^\/settings\/check(\/elevenlabs)?$/, { ok: 'yes' }],
  ['GET', /^\/cards$/, { cards: 'list' }],
  ['POST', /^\/cards\/grade$/, { card: 'object' }],
  ['POST', /^\/cards\/decline$/, { declined: 'text' }],
  ['GET', /^\/results$/, { rows: 'list', learning: 'object' }],
  ['POST', /^\/transcribe$/, { text: 'text' }],
  ['POST', /^\/speak\/stream$/, {}],
  ['GET', /^\/sessions\/[^/]+$/, SESSION],
  ['POST', /^\/sessions$/, { id: 'text' }],
  ['POST', /^\/sessions\/[^/]+\/(say|reply|finish)$/, SESSION],
  ['POST', /^\/sessions\/[^/]+\/flag$/, { flagged: 'list' }],
  ['POST', /^\/sessions\/[^/]+\/seen$/, {}],
  ['GET', /^\/code\/[^/]+$/, ATTEMPT],
  ['POST', /^\/code$/, { id: 'text' }],
  ['POST', /^\/code\/add$/, { lesson: 'text' }],
  ['POST', /^\/code\/[^/]+\/understand$/, { mark: 'text', said: 'text' }],
  ['POST', /^\/code\/[^/]+\/plan$/, { done: 'yes', results: 'list' }],
  ['POST', /^\/code\/[^/]+\/run$/, { results: 'list' }],
  ['POST', /^\/code\/[^/]+\/help$/, { text: 'text' }],
  ['POST', /^\/code\/[^/]+\/match$/, { sentences: 'list' }],
  ['POST', /^\/code\/[^/]+\/puzzle$/, { right: 'list', done: 'yes' }],
  ['POST', /^\/code\/[^/]+\/probe$/, { mark: 'text', said: 'text' }],
  ['POST', /^\/code\/[^/]+\/trace$/, { steps: 'list', stops: 'list', test: 'object' }],
  ['POST', /^\/code\/[^/]+\/predict$/, { mark: 'text', answer: 'text' }],
  ['POST', /^\/code\/[^/]+\/explain$/, { session: 'text' }],
];

/** What the answer of a route must have. A route without a row is a mistake in this file (contract.test.js). */
const shapeOf = (method, path) => {
  const route = path.split('?')[0];
  return SHAPES.find(([verb, pattern]) => verb === method && pattern.test(route))?.[2];
};

/** The name of the first field an answer lacks or has in another form, or '' when it is as expected. */
export function missing(method, path, data) {
  const shape = shapeOf(method, path);
  if (!shape) return 'route';
  if (!is.object(data)) return 'body';
  return Object.keys(shape).find((name) => !is[shape[name]](data[name])) || '';
}
