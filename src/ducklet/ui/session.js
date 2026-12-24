// The Explain step at #session/<id>: the live session, or its summary once it is over. The same address shows both.

import { get } from './api.js';
import { h, trouble, twice } from './dom.js';
import { homeLink } from './parts.js';
import { session as words } from './strings-session.js';

const missingPage = () =>
  h(
    'div',
    { class: 'page narrow' },
    h('h1', { text: words.missing }),
    h('p', { class: 'lead', text: words.missingHint }),
    h('p', { class: 'actions' }, homeLink()),
  );

const summaryPage = () => twice(() => import('./summary.js'));

export async function sessionScreen(view, id, ctx) {
  const loaded = await get(`/sessions/${encodeURIComponent(id || 'none')}`);
  if (!ctx.alive()) return null;
  if (!loaded.ok) {
    view.append(loaded.status === 404 ? missingPage() : trouble(loaded));
    return null;
  }
  if (loaded.data.done) {
    const { openSummary } = await summaryPage();
    return ctx.alive() ? openSummary(view, loaded.data, ctx) : null;
  }
  const { openLive } = await twice(() => import('./session-live.js'));
  if (!ctx.alive()) return null;
  let cleanup = openLive(view, loaded.data, async (data) => {
    const { openSummary } = await summaryPage();
    if (!ctx.alive()) return;
    cleanup();
    view.replaceChildren();
    cleanup = openSummary(view, data, ctx);
  });
  summaryPage().catch(() => {}); // it comes next: fetched while the learner explains
  return () => cleanup();
}
