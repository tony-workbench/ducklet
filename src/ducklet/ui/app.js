// Ducklet, the page. The address after # names the screen, so a reload keeps it.

import { app, loadLessons, loadSettings } from './api.js';
import { trouble } from './dom.js';
import { cardsScreen, homeScreen, pickScreen, resultsScreen, settingsScreen } from './screens.js';
import { sessionScreen } from './session.js';
import { addCodeScreen, codeScreen, skillScreen } from './code.js';

const SCREENS = {
  pick: pickScreen, home: homeScreen, session: sessionScreen, cards: cardsScreen,
  results: resultsScreen, settings: settingsScreen, code: codeScreen, add: addCodeScreen, skills: skillScreen,
};
const view = document.getElementById('view');
document.querySelector('.skip').onclick = () => view.focus();
let cleanup = null;
let turn = 0;

function go(target) {
  if (location.hash === `#${target}`) route();
  else location.hash = target;
}

async function route() {
  const my = ++turn;
  if (cleanup) cleanup();
  cleanup = null;
  let [name, arg] = location.hash.replace(/^#/, '').split('/');
  if (!SCREENS[name]) name = 'home';
  if (!app.friend && ['home', 'session', 'cards', 'code', 'add', 'skills'].includes(name)) name = 'pick';
  document.body.dataset.screen = name;
  document.body.dataset.friend = app.friend || '';  // each friend has their own colours (friends.css)
  for (const link of document.querySelectorAll('[data-nav]')) {
    if (link.dataset.nav === name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  view.replaceChildren();
  window.scrollTo(0, 0);
  const done = await SCREENS[name](view, arg, { go, alive: () => my === turn });
  if (my === turn) {
    cleanup = done;
    const heading = view.querySelector('h1')?.textContent;  // the tab and the history say which screen this is
    document.title = heading ? `${heading} · Ducklet` : 'Ducklet';
  }
  else if (done) done();
}

async function boot() {
  const [lessons] = await Promise.all([loadLessons(), loadSettings()]);
  if (!lessons.ok) {
    view.append(trouble(lessons));
    return;
  }
  window.addEventListener('hashchange', route);
  route();
}

boot();
