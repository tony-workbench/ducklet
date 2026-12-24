// Ducklet, the page. The address after # names the screen, so a reload keeps it. Each screen is its own file with
// its own style sheets, loaded when it is first opened (or when a link to it is pointed at).

import { app, isDemo, loadLessons, loadSettings, reportError, unlock } from './api.js';
import { trouble, twice } from './dom.js';
import { thinkingDots } from './parts.js';
import { loadSheets, sheetsOf } from './sheets.js';
import { common } from './strings.js';

const SCREENS = new Map([
  ['pick', () => import('./pick.js').then((m) => m.pickScreen)],
  ['home', () => import('./home.js').then((m) => m.homeScreen)],
  ['session', () => import('./session.js').then((m) => m.sessionScreen)],
  ['cards', () => import('./cards.js').then((m) => m.cardsScreen)],
  ['results', () => import('./results.js').then((m) => m.resultsScreen)],
  ['settings', () => import('./settings.js').then((m) => m.settingsScreen)],
  ['code', () => import('./code.js').then((m) => m.codeScreen)],
  ['add', () => import('./add.js').then((m) => m.addCodeScreen)],
  ['skills', () => import('./skills.js').then((m) => m.skillScreen)],
]);
if (isDemo) SCREENS.set('intro', () => import('./demo-intro.js').then((m) => m.introScreen));
const WITH_FRIEND = new Set(['home', 'session', 'cards', 'code', 'add', 'skills']); // they need a friend picked
const LOADING_AFTER_MS = 250; // a screen that is there sooner shows no loading dots

/** The function that draws a screen, once its code and its style sheets are here. */
function fetchScreen(name) {
  return twice(async () => {
    const [screen] = await Promise.all([SCREENS.get(name)(), loadSheets(sheetsOf(name))]);
    return screen;
  });
}

const view = document.getElementById('view');
let cleanup = null;
let turn = 0;

function go(target) {
  if (location.hash === `#${target}`) route();
  else location.hash = target;
}

/** The screen and its argument that an address names; anything else is the home screen. */
function where() {
  const [name, arg] = location.hash.replace(/^#/, '').split('/');
  if (isDemo && !name && !app.friend) return ['intro', undefined]; // a visitor's first look
  if (!SCREENS.has(name) || (isDemo && name === 'add')) return ['home', undefined]; // the demo cannot make a problem
  return [name, arg];
}

function markNav(name) {
  document.body.dataset.screen = name;
  document.body.dataset.friend = app.friend || ''; // each friend has their own colours (friend.css)
  for (const link of document.querySelectorAll('[data-nav]')) {
    if (link.dataset.nav === name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}

/** Dots in the middle of the empty page while a screen takes its time. */
function loading() {
  const dots = thinkingDots(common.loading);
  dots.el.classList.add('page-loading');
  const timer = setTimeout(() => view.append(dots.el), LOADING_AFTER_MS);
  return () => {
    clearTimeout(timer);
    dots.el.remove();
  };
}

/** A screen draws into its own box, which joins the page when it is ready; a screen left before that never does. */
async function draw(name, arg, my) {
  const box = document.createElement('div');
  box.className = 'screen';
  box.dataset.screen = name;
  view.replaceChildren(box);
  const loaded = loading();
  try {
    const screen = await fetchScreen(name).catch((error) => {
      if (!window.reloadOnce?.()) throw error;
      return () => null; // the page is on its way out
    });
    if (my !== turn) return null;
    return await screen(box, arg, { go, alive: () => my === turn, ready: loaded });
  } catch (error) {
    reportError(error);
    if (my === turn) box.replaceChildren(trouble({ error: common.somethingWrong }));
    return null;
  } finally {
    loaded();
  }
}

async function route() {
  if (location.hash.startsWith('#key=')) return open();
  const my = ++turn;
  cleanup?.();
  cleanup = null;
  let [name, arg] = where();
  if (!app.friend && WITH_FRIEND.has(name)) [name, arg] = ['pick', undefined];
  markNav(name);
  window.scrollTo(0, 0);
  const done = await draw(name, arg, my);
  if (my !== turn) return done?.();
  cleanup = done;
  const heading = view.querySelector('h1')?.textContent; // the tab and the history say which screen this is
  document.title = heading ? common.titled(heading) : common.title;
}

/** The address printed by the server holds a key: it is exchanged once and leaves the address bar. */
async function open() {
  const key = location.hash.slice('#key='.length);
  history.replaceState(null, '', location.pathname);
  if (await unlock(key)) return start();
  view.replaceChildren(trouble({ down: common.locked, error: '' }));
}

/** A link's screen starts loading when it is pointed at or focused. */
function prefetch(event) {
  const href = event.target.closest?.('a[href^="#"]')?.getAttribute('href');
  const name = href?.slice(1).split('/')[0];
  if (SCREENS.has(name)) fetchScreen(name).catch(() => {});
}

let listening = false;
function listen() {
  if (listening) return;
  listening = true;
  window.addEventListener('hashchange', route);
  document.addEventListener('pointerover', prefetch, { passive: true });
  document.addEventListener('focusin', prefetch);
}

async function start() {
  const [lessons] = await Promise.all([loadLessons(), loadSettings(), isDemo && twice(() => loadSheets(['demo']))]);
  listen();
  if (lessons.ok) return route();
  view.replaceChildren(trouble(lessons));
}

document.querySelector('.skip').addEventListener('click', () => view.focus());
if (!isDemo) {
  window.addEventListener('error', (e) => reportError(e.error, `${e.filename}:${e.lineno}`));
  window.addEventListener('unhandledrejection', (e) => reportError(e.reason));
}
if (location.hash.startsWith('#key=')) open();
else start();
