// Which style sheets a screen needs. index.html loads the four that every screen has (tokens, base, button, friend);
// the others come with the first screen that asks for them and stay.

const ORDER = [
  'input',
  'say',
  'pick',
  'home',
  'session',
  'code',
  'understand',
  'plan',
  'write',
  'trace',
  'summary',
  'cards',
  'results',
  'settings',
  'demo',
  'demo-intro',
]; // where two sheets say something of one element, the later one wins

const NEEDS = {
  pick: ['pick'],
  home: ['home'],
  session: ['input', 'say', 'session', 'code', 'write', 'summary', 'cards'],
  cards: ['summary', 'cards'],
  results: ['results'],
  settings: ['input', 'home', 'settings'],
  code: ['input', 'say', 'session', 'code', 'understand', 'plan', 'write', 'trace'],
  add: ['input', 'write', 'settings'],
  skills: ['results'],
  intro: ['code', 'demo-intro'],
};

/** The sheets a screen needs beside the four of index.html. */
export const sheetsOf = (screen) => NEEDS[screen] || [];

const links = new Map(); // sheet -> the promise of it being in use

function load(name) {
  if (links.has(name)) return links.get(name);
  const link = document.createElement('link');
  const loaded = new Promise((resolve, reject) => {
    link.addEventListener('load', resolve);
    link.addEventListener('error', () => {
      links.delete(name); // the next try asks for it again
      link.remove();
      reject(new Error(`${name}.css did not load`));
    });
  });
  link.rel = 'stylesheet';
  link.href = `${name}.css`;
  link.dataset.sheet = name;
  const after = [...document.querySelectorAll('link[data-sheet]')].find(
    (other) => ORDER.indexOf(other.dataset.sheet) > ORDER.indexOf(name),
  );
  if (after) after.before(link);
  else document.head.append(link);
  links.set(name, loaded);
  return loaded;
}

/** Resolves when every named sheet is in use. */
export const loadSheets = (names) => Promise.all(names.map(load));
