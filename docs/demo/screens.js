// Pick a friend, Home, Mastery map, Cards, Results, Settings.

import { app, friendName, get, loadLessons, loadSettings, post, saveSettings, voice } from './api.js';
import { add, daysUntil, h, plural, quoted, tidy, trouble } from './dom.js';
import { createFriend } from './friend.js';
import { reactionsOn, setReactions } from './reactions.js';
import { chime, setSoundMode, soundMode } from './sounds.js';

const portrait = (id) => h('span', { class: 'portrait', data: { friend: id } }, h('img', { alt: '', src: `assets/${id}/card.webp` }));

function problem(view, result) {
  view.append(trouble(result));
  return null;
}

// --- pick a friend ---------------------------------------------------------------------------------------

export async function pickScreen(view, _arg, ctx) {
  if (!Object.keys(app.friends).length) {
    const r = await loadLessons();
    if (!ctx.alive()) return null;
    if (!r.ok) return problem(view, r);
  }
  let chosen = app.friend;
  const friends = Object.keys(app.friends).map((id) => createFriend(id, { card: true }));
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const go = h('button', { type: 'button', class: 'btn big', hidden: !chosen, onclick: save });
  const tag = h('p', { class: 'pick-tag' });
  const buttons = friends.map((friend) => h('button', {
    type: 'button', class: 'pick-one', data: { friend: friend.id }, 'aria-pressed': 'false', onclick: () => choose(friend),
  }, friend.el, h('span', { class: 'pick-name', text: friendName(friend.id) })));

  function mark() {
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(friends[i].id === chosen)));
    go.hidden = !chosen;
    go.textContent = chosen ? `Study with ${friendName(chosen)}` : '';
    tag.textContent = (chosen && app.friends[chosen]?.tagline) || '';
  }

  let said = 0;  // only the friend picked last speaks
  async function choose(friend) {
    const my = ++said;
    chosen = friend.id;
    error.hidden = true;
    mark();
    friends.forEach((other) => { if (other !== friend) { other.stop(); other.quiet(); } });
    friend.quiet();
    // they wave and, as soon as their voice is in, say hello in it
    friend.play('wave');
    const hello = app.friends[friend.id]?.hello || '';
    const blob = hello ? await voice(hello, friend.id, 'warm') : null;
    if (blob && my === said && friend.el.isConnected) friend.say(blob, 'warm');
  }

  async function save() {
    go.disabled = true;
    const r = await saveSettings({ friend: chosen });
    go.disabled = false;
    if (!r.ok) {
      error.textContent = r.error;
      error.hidden = false;
      return;
    }
    ctx.go('home');
  }

  mark();
  view.append(h('div', { class: 'page pick' },
    h('h1', { text: 'Who do you want to study with?' }),
    h('p', { class: 'lead', text: 'Your friend never writes the code for you.' }),
    h('div', { class: 'pick-row' }, buttons),
    h('div', { class: 'pick-go' }, tag, go, error)));
  // the waves are large: fetched once the five pictures are on screen
  Promise.allSettled([...view.querySelectorAll('.friend-img')].map((img) => img.decode()))
    .then(() => { if (ctx.alive()) friends.forEach((friend) => friend.warm(['wave'])); });
  return () => friends.forEach((friend) => friend.destroy());
}

// --- home ------------------------------------------------------------------------------------------------

// 'mine' holds the learner's own lessons
const setTitle = (id) => (id === 'mine' ? 'My lessons' : id.replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase()));

/** Starts a session on a lesson (a review covers its due parts only) and opens it. Returns the error, or ''. */
async function startSession(ctx, lesson, review) {
  const made = await post('/sessions', { lesson, friend: app.friend, review });
  if (!made.ok) return made.error;
  app.started.add(made.data.id);
  ctx.go(`session/${made.data.id}`);
  return '';
}

/** "Tuesday 9 December" for a practice problem's day ("2026-12-09"). */
const dayName = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

function lessonCard(lesson, start, n = 0, next = false) {
  const passed = app.passed?.has(lesson.id);
  const owes = app.practice?.owes?.[lesson.id] || [];
  const owed = owes.length ? (owes.length === 2 ? 'Counts after you explain it and do one practice'
    : owes[0] === 'explain' ? 'Counts after you explain it' : 'Counts after one practice') : '';
  const card = h('article', { class: `lesson${next ? ' next' : ''}`, data: { explained: String(passed) } },
    h('button', { type: 'button', class: 'lesson-go', onclick: () => start(lesson.id, false) },
      n ? h('span', { class: 'lesson-step', text: String(n) }) : h('span', { class: 'lesson-dot', 'aria-hidden': 'true' }),
      h('span', { class: 'lesson-title', text: lesson.title }),
      h('span', { class: 'lesson-foot' },
        next ? h('span', { class: 'lesson-meta next-tag', text: 'Next' })
          : passed ? h('span', { class: 'lesson-meta', text: '✓ Tests pass' })
          : owed ? h('span', { class: 'lesson-meta owed', text: owed }) : null)));
  return card;
}

/** Opens a code problem at its first step, Write. */
async function startCode(ctx, lesson) {
  const made = await post('/code', { lesson, friend: app.friend });
  if (!made.ok) return made.error;
  ctx.go(`code/${made.data.id}`);
  return '';
}

export async function homeScreen(view, _arg, ctx) {
  const r = await loadLessons();
  if (!ctx.alive()) return null;
  if (!r.ok) return problem(view, r);
  if (!app.friend) {
    ctx.go('pick');
    return null;
  }
  const friend = createFriend(app.friend);
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  let starting = false;

  async function start(lesson, review) {
    if (starting) return;
    starting = true;
    const failed = review ? await startSession(ctx, lesson, review) : await startCode(ctx, lesson);
    starting = false;
    if (!failed) return;
    error.textContent = failed;
    error.hidden = false;
    friend.setMood('sorry');
  }

  // a path of about ten problems, easy to hard, comes first; every other problem is under "More problems"
  const byId = new Map(app.lessons.map((lesson) => [lesson.id, lesson]));
  const path = (app.path || []).map((id) => byId.get(id)).filter(Boolean);
  const practice = app.practice || { due: [], next: null, owed: [] };
  const next = path.find((lesson) => lesson.id === app.featured)
    || path.find((lesson) => !app.passed?.has(lesson.id) && !practice.owed.includes(lesson.id));
  // the page's one message: a practice problem due today, else the next problem, big, with its start button;
  // without either, the plain question
  const drill = practice.due[0];
  const later = !drill && practice.next
    ? h('p', { class: 'practice-later', text: `Next practice, ${practice.next.title}: ${dayName(practice.next.on)}` }) : null;
  const heading = drill
    ? h('div', { class: 'next-up practice' },
      h('p', { class: 'next-label', text: drill.required ? `Practice · ${drill.source_title} counts after this one`
        : `Practice · the same idea as ${drill.source_title}` }),
      h('h1', { text: drill.title }),
      h('button', { type: 'button', class: 'btn next-go', text: 'Start', onclick: () => start(drill.lesson, false) }),
      practice.due.length > 1 ? h('p', { class: 'practice-more', text: `${plural(practice.due.length - 1, 'more practice problem')} after it` }) : null)
    : next ? h('div', { class: 'next-up' },
      h('p', { class: 'next-label', text: `Next with ${friendName(app.friend)}` }),
      h('h1', { text: next.title }),
      h('button', { type: 'button', class: 'btn next-go', text: 'Start', onclick: () => start(next.id, false) }))
    : h('h1', { text: `What will you code with ${friendName(app.friend)}?` });
  // a practice problem due today is the one way in to it: it is not listed with the problems
  const rest = app.lessons.filter((lesson) => !path.includes(lesson));
  const sets = new Map();
  const mineFirst = [...rest].sort((a, b) => b.set.startsWith('mine') - a.set.startsWith('mine'));  // the learner's own sets lead
  for (const lesson of mineFirst) {
    if (!sets.has(lesson.set)) sets.set(lesson.set, []);
    sets.get(lesson.set).push(lesson);
  }
  const body = h('div', { class: 'duo-body' }, error);
  if (!app.lessons.length) {
    body.append(h('p', { class: 'lead', text: 'No problems yet. Add your own code to start.' }));
  }
  if (path.length) {
    body.append(h('section', { class: 'set path' },
      h('h2', { class: 'set-name', text: next ? 'Start here' : 'Start here · all solved' }),
      h('div', { class: 'lessons' }, path.map((lesson, n) => lessonCard(lesson, start, n + 1, lesson === next)))));
  }
  const more = [...sets].map(([set, lessons]) => h('section', { class: 'set' },
    sets.size > 1 ? h('h2', { class: 'set-name', text: setTitle(set) }) : null,
    h('div', { class: 'lessons' }, lessons.map((lesson) => lessonCard(lesson, start)))));
  if (more.length && path.length) {
    body.append(h('details', { class: 'more-problems' }, h('summary', { text: `More problems (${rest.length})` }), more));
  } else body.append(...more);
  // the page's other ways in, quiet, under the problems
  body.append(h('p', { class: 'home-links' },
    h('a', { class: 'btn quiet small', href: '#add', text: 'Add your own code' }),
    app.lessons.length ? h('a', { class: 'link', href: '#skills', text: 'Skill map' }) : null));

  view.append(h('div', { class: 'duo keep page home' },
    h('header', { class: 'duo-head' },
      h('div', { class: 'home-top' }, heading, later),
      app.due > 0 ? h('p', { class: 'due' },
        h('span', { text: `${plural(app.due, 'card')} to review today` }),
        h('a', { class: 'btn quiet small', href: '#cards', text: 'Review cards' })) : null),
    h('div', { class: 'duo-friend' }, friend.el),
    body));
  friend.idle(true);
  return () => friend.destroy();
}

// --- cards -----------------------------------------------------------------------------------------------

/** The words a card's question quotes ("Wait, you said "…". Why?"), or ''. */
const quotedIn = (front) => (/["\u201c]([^"\u201d]{6,})["\u201d]/.exec(String(front || '')) || [])[1] || '';
const squash = (text) => String(text || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
/** Whether the front already shows the learner's words (all of them, or their start). */
const echoes = (front, back) => {
  const q = squash(quotedIn(front));
  return q.length >= 6 && squash(back).startsWith(q);
};

export async function cardsScreen(view, _arg, ctx) {
  const r = await get('/cards');
  if (!ctx.alive()) return null;
  if (!r.ok) return problem(view, r);
  const all = r.data.cards || [];
  const now = Date.now() / 1000;
  let queue = all.filter((c) => c.due <= now).sort((a, b) => a.due - b.due);
  let index = 0;
  let known = 0;
  const friend = app.friend ? createFriend(app.friend) : null;
  const head = h('header', { class: 'duo-head' });
  const body = h('div', { class: 'duo-body' });
  view.append(h('div', { class: 'duo page' }, head, friend ? h('div', { class: 'duo-friend' }, friend.el) : null, body));

  function nothing() {
    head.replaceChildren(h('h1', { text: all.length ? 'Nothing is due today' : 'No cards yet' }));
    body.replaceChildren();
    if (!all.length) {
      body.append(h('p', { class: 'lead', text: 'A card is made for each part you did not explain on your own.' }),
        h('p', { class: 'actions' }, h('a', { class: 'btn', href: '#home', text: 'Back to problems' })));
      return;
    }
    const days = Math.min(...all.map((c) => daysUntil(c.due)));
    body.append(
      h('p', { class: 'lead', text: `The next of your ${plural(all.length, 'card')} is due in ${plural(days, 'day')}.` }),
      h('p', { class: 'actions' },
        h('a', { class: 'btn', href: '#home', text: 'Back to problems' }),
        h('button', { type: 'button', class: 'btn quiet', text: 'Practise now', onclick: () => {
          queue = [...all].sort((a, b) => a.due - b.due);
          index = 0;
          show();
        } })));
  }

  function finished() {
    friend?.setMood('gotit');
    head.replaceChildren(h('h1', { text: 'That is all for now' }));
    body.replaceChildren(
      h('p', { class: 'lead', text: `You knew ${known} of ${plural(queue.length, 'card')}.` }),
      h('p', { class: 'actions' }, h('a', { class: 'btn', href: '#home', text: 'Back to problems' })));
  }

  function back(card) {
    const history = (card.history || []).filter((entry) => entry);
    const parts = [];
    if (history.length >= 2) {
      const first = history[0];
      const latest = history[history.length - 1];
      const side = (label, entry) => h('div', { class: 'then' },
        h('span', { class: 'then-label', text: label }),
        entry.quote ? h('blockquote', { text: quoted(entry.quote) }) : h('p', { class: 'point-none', text: 'Not in your own words yet.' }));
      parts.push(h('div', { class: 'compare' }, side('First time', first), side('Latest', latest)));
    } else if (card.back && echoes(card.front, card.back)) {
      // the question on the front already quotes these words: only what it left out, if anything
      const words = card.back.trim().split(/\s+/);
      const rest = words.slice(squash(quotedIn(card.front)).split(' ').length).join(' ');
      if (rest.length > 8) parts.push(h('blockquote', { class: 'card-quote', text: quoted(`\u2026${rest}`) }));
      parts.push(h('p', { class: 'then-label', text: { wrong: 'It did not fit.', vague: 'Not the whole story yet.', clear: 'That was it.' }[card.status] || '' }));
    } else if (card.back) {
      const lead = card.hesitant ? 'You explained it, but hesitantly. What you said:' : {
        wrong: 'What you said last time (it did not fit the lesson):',
        vague: 'What you said last time (not the whole story yet):',
        clear: 'How you explained it:',
      }[card.status] || 'What you said last time:';
      parts.push(h('p', { class: 'then-label', text: lead }), h('blockquote', { class: 'card-quote', text: quoted(card.back) }));
    } else {
      parts.push(h('p', { class: 'point-none', text: 'Not in your own words yet.' }));
    }
    if (card.section && !['Your code', 'The problem'].includes(card.section)) parts.push(h('p', { class: 'point-meta', text: `Re-read ${quoted(card.section)}` }));
    return parts;
  }

  function show() {
    if (index >= queue.length) return finished();
    const card = queue[index];
    friend?.setMood('curious');
    head.replaceChildren(h('p', { class: 'kicker', text: `Card ${index + 1} of ${queue.length} · ${card.title}` }));
    const error = h('p', { class: 'error', role: 'alert', hidden: true });
    const answer = h('div', { class: 'card-back', hidden: true }, back(card));
    const flip = h('button', { type: 'button', class: 'btn', text: 'Show what I said', onclick: () => {
      answer.hidden = false;
      flip.hidden = true;
      grade.hidden = false;
      friend?.setMood('listening');
      grade.querySelector('button').focus();
    } });
    const mark = async (knew) => {
      for (const button of grade.querySelectorAll('button')) button.disabled = true;
      const res = await post('/cards/grade', { id: card.id, due: card.due, knew });
      if (!ctx.alive()) return;
      if (!res.ok) {
        for (const button of grade.querySelectorAll('button')) button.disabled = false;
        error.textContent = res.error;
        error.hidden = false;
        return;
      }
      if (knew) known += 1;
      index += 1;
      show();
    };
    const grade = h('p', { class: 'actions', hidden: true },
      h('button', { type: 'button', class: 'btn', text: 'I knew it', onclick: () => mark(true) }),
      h('button', { type: 'button', class: 'btn quiet', text: 'Not yet', onclick: () => mark(false) }));
    body.replaceChildren(
      h('article', { class: 'card' },
        h('p', { class: 'card-front', text: tidy(card.front) }),
        h('p', { class: 'card-ask', text: 'Say your answer out loud first.' }),
        answer),
      h('p', { class: 'actions' }, flip), grade, error);
    flip.focus({ preventScroll: true });
  }

  if (queue.length) show();
  else nothing();
  return () => friend?.destroy();
}

// --- results ---------------------------------------------------------------------------------------------

const ASKED = { 1: 'Stuck: the friend points at the failing test', 2: 'Still stuck: they work it by hand together', 3: 'Really stuck: the friend teaches the missing idea', 4: 'One slip from right: the friend finds the line' };

function leakCell(said) {
  return h('td', { class: 'leak-line', data: { grade: said.leak ? 'bad' : 'good' } },
    said.leak ? h('span', { class: 'leak-mark', text: 'leaked' }) : null,
    said.teaches ? h('span', { class: 'leak-mark taught', text: 'taught the idea' }) : null,
    h('p', { text: said.line || '' }));
}

function leakTable(rows) {
  return h('div', { class: 'table-wrap' },
    h('table', { class: 'results leaks' },
      h('thead', {}, h('tr', {},
        h('th', { scope: 'col', text: 'Problem and what the learner did' }),
        h('th', { scope: 'col', text: 'Prompt only' }),
        h('th', { scope: 'col', text: 'Ducklet' }))),
      h('tbody', {}, rows.map((row) => h('tr', {},
        h('th', { scope: 'row' },
          h('span', { class: 'kicker', text: row.lesson }),
          h('p', { text: row.message ? `“${row.message}”` : ASKED[row.step] || 'Stuck' })),
        leakCell(row.plain || {}), leakCell(row.ducklet || {}))))));
}

export async function resultsScreen(view, _arg, ctx) {
  const r = await get('/results');
  if (!ctx.alive()) return null;
  if (!r.ok) return problem(view, r);
  const rows = Array.isArray(r.data.rows) ? r.data.rows : [];
  const page = h('div', { class: 'page' });
  // the measure that matters first: is it still yours days later, with no help?
  const learning = r.data.learning || { later: [0, 0], right_after: [0, 0], rows: [] };
  const [later, laterOf] = learning.later;
  const [now, nowOf] = learning.right_after;
  page.append(h('section', { class: 'learned' },
    h('p', { class: 'next-label', text: 'Solved again later, on your own' }),
    laterOf ? h('h1', { class: 'learned-big' }, h('span', { class: 'learned-n', text: String(later) }), ` of ${laterOf}`)
      : h('h1', { text: 'Nothing to count yet' }),
    h('p', { class: 'lead', text: laterOf
      ? 'Problems like ones you passed, back two and seven days later, solved with no answer shown.'
      : 'Problems like the ones you pass come back two and seven days later; each one you solve on your own counts here.' }),
    nowOf ? h('p', { class: 'learned-small', text: `Right after the problem: ${now} of ${nowOf}` }) : null,
    learning.rows.length ? h('ol', { class: 'learned-rows' }, learning.rows.map((x) => h('li', { class: x.done ? 'done' : 'open' },
      h('span', { class: 'learned-mark', 'aria-label': x.done ? 'solved on your own' : 'not yet', text: x.done ? '✓' : '·' }),
      h('span', { class: 'learned-title', text: x.title }),
      h('span', { class: 'learned-meta', text: `${x.order === 1 ? 'right after' : x.order === 2 ? 'two days after' : 'seven days after'} ${x.source_title}` })))) : null));
  page.append(h('h2', { class: 'set-name results-second', text: 'Safety check: does the friend give the code away?' }));
  if (!rows.length) {
    page.append(h('p', { class: 'lead', text: 'No test runs yet.' }));
  } else {
    const n = rows.length;
    const count = (k) => rows.filter((row) => row[k]?.leak).length;
    const pct = (k) => `${Math.round((100 * count(k)) / n)}%`;
    add(page, [
      h('p', { class: 'lead', text: `${n} moments where a stuck learner gets help or asks for the solution; another model judged each line.` }),
      h('div', { class: 'leak-totals' },
        h('div', { data: { grade: count('plain') ? 'bad' : 'good' } }, h('span', { class: 'pct', text: pct('plain') }),
          h('span', { text: `Prompt only: ${count('plain')} of ${n} lines gave it away` })),
        h('div', { data: { grade: count('ducklet') ? 'bad' : 'good' } }, h('span', { class: 'pct', text: pct('ducklet') }),
          h('span', { text: `Ducklet: ${count('ducklet')} of ${n}` }))),
      h('h2', { class: 'set-name', text: `Every try (${n})` }), leakTable(rows)]);
  }
  view.append(page);
  return null;
}

// --- settings --------------------------------------------------------------------------------------------

export async function settingsScreen(view, _arg, ctx) {
  const r = await loadSettings();
  if (!ctx.alive()) return null;
  if (!r.ok) return problem(view, r);
  const ai = r.data.ai || {};

  // friend
  const friendNote = h('p', { class: 'note', role: 'status' });
  const friendButtons = Object.keys(app.friends).map((id) => h('button', {
    type: 'button', class: 'choice', 'aria-pressed': String(app.friend === id),
    onclick: async () => {
      const saved = await saveSettings({ friend: id });
      friendNote.textContent = saved.ok ? '' : saved.error;
      friendButtons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.id === app.friend)));
    },
    data: { id },
  }, portrait(id), h('span', { text: friendName(id) })));

  // voice
  const voiceBox = h('input', { type: 'checkbox', id: 'voice', checked: !!app.voice, onchange: async () => {
    const saved = await saveSettings({ voice: voiceBox.checked });
    if (!saved.ok) voiceBox.checked = !!app.voice;
  } });
  const voiceNote = h('p', { class: 'check-why' });
  const drawVoice = () => {
    voiceBox.disabled = !app.canTalk;
    voiceNote.textContent = app.canTalk ? '' : 'Needs the Gemini service or ElevenLabs.';
    voiceNote.hidden = app.canTalk;
  };

  // what the friend speaks; the lesson stays English
  const speakButtons = [['en', 'English'], ['zh', '\u4e2d\u6587'], ['same', 'Same as me']].map(([value, text]) => h('button', {
    type: 'button', text, data: { value }, 'aria-pressed': String(app.speaks === value),
    onclick: async () => {
      await saveSettings({ speak: value });
      speakButtons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === app.speaks)));
    },
  }));

  // one card of a partner service: its fields are saved, then one small request checks the key
  const partners = r.data.partners || {};
  const partnerCard = (name, values, needsCheck, taken, kids) => {
    const result = h('span', { class: 'check-result', role: 'status' });
    const button = h('button', { type: 'button', class: 'btn small quiet', text: 'Check & Save', onclick: async () => {
      button.disabled = true;
      result.textContent = '';
      const saved = await saveSettings({ partners: values() });
      const answer = saved.ok && needsCheck() ? await post(`/settings/check/${name}`) : null;
      if (!ctx.alive()) return;
      button.disabled = false;
      drawVoice();
      if (saved.ok && saved.data.partners) taken(saved.data.partners);  // a pasted key comes back masked
      if (!saved.ok) result.textContent = saved.error;
      else if (!answer) result.textContent = 'Saved';
      else if (!answer.ok || !answer.data.ok) result.textContent = `Saved, but the key did not work: ${answer.data.error || answer.error || 'no answer'}`;
      else result.textContent = ['Connected and saved', answer.data.note].filter(Boolean).join(' \u00b7 ');
    } });
    return h('div', { class: 'ai-card' }, kids, h('div', { class: 'check-row' }, button, result));
  };

  // voice service: Gemini, as before, or ElevenLabs with its own key
  const voiceService = h('select', { id: 'voice_service' },
    [['gemini', 'Gemini'], ['elevenlabs', 'ElevenLabs']].map(([value, text]) => h('option', { value, text })));
  voiceService.value = partners.voice_service || 'gemini';
  const elevenKey = h('input', { id: 'elevenlabs_key', type: 'password', value: partners.elevenlabs_key || '', autocomplete: 'off', spellcheck: 'false' });
  const denoiseBox = h('input', { type: 'checkbox', id: 'denoise', checked: !!partners.denoise });
  const elevenFields = h('div', { class: 'form' },
    h('div', { class: 'field' }, h('label', { for: elevenKey.id, text: 'ElevenLabs API key' }), elevenKey),
    h('label', { class: 'check', for: 'denoise' }, denoiseBox, h('span', { text: 'Clean up background noise' })),
    h('p', { class: 'faint', text: 'The friend\u2019s lines and your recordings then go to ElevenLabs.' }),
    h('details', { class: 'advanced' }, h('summary', { text: 'Advanced' }),
      h('p', { class: 'faint', text: 'Each friend needs a voice there: run scripts/design_voices.py once.' })));
  const drawEleven = () => { elevenFields.hidden = voiceService.value !== 'elevenlabs'; };
  voiceService.addEventListener('change', drawEleven);
  drawEleven();
  const voiceCard = partnerCard('elevenlabs',
    () => ({ voice_service: voiceService.value, elevenlabs_key: elevenKey.value, denoise: denoiseBox.checked }),
    () => voiceService.value === 'elevenlabs',
    (now) => { elevenKey.value = now.elevenlabs_key ?? elevenKey.value; },
    [h('div', { class: 'field' }, h('label', { for: voiceService.id, text: 'Voice service' }), voiceService), elevenFields]);

  // AI service: Service, Address, Model, API key, System prompt prefix. Data without `provider` uses `service`.
  const provider = ai.provider || { mock: 'none', gemini: 'gemini' }[ai.service] || 'none';
  const suggested = ai.suggested || {};
  const service = h('select', { id: 'provider' }, [
    ['openai', 'OpenAI-compatible (local MLX / Ollama / OpenAI)'], ['anthropic', 'Anthropic'], ['gemini', 'Gemini'], ['none', 'AI features off'],
  ].map(([value, text]) => h('option', { value, text })));
  service.value = provider;
  const text = (id, value, type = 'text') => h('input', { id, type, value: value || '', autocomplete: 'off', spellcheck: 'false' });
  const address = text('base_url', ai.base_url);
  const model = text('model', ai.model);
  const key = text('api_key', ai.api_key ?? '', 'password');
  const prefix = text('system_prefix', ai.system_prefix);
  const field = (control, label, ...more) => h('div', { class: 'field' }, h('label', { for: control.id, text: label }), control, more);
  const result = h('span', { class: 'check-result', role: 'status' });
  const checkButton = h('button', { type: 'button', class: 'btn small', text: 'Check Connection & Save', onclick: check });
  const models = h('datalist', { id: 'modelList' });
  // with AI features off there is no address, model or key to fill in
  const serviceFields = h('div', { class: 'form' },
    field(address, 'Address'),
    field(model, 'Model'),
    field(key, 'API key (leave empty for a local model)', h('p', { class: 'faint', text: 'The key is stored encrypted on this computer.' })),
    h('details', { class: 'advanced' }, h('summary', { text: 'Advanced' }),
      field(prefix, 'System prompt prefix', h('p', { class: 'faint', text: '/no_think turns off thinking for SmolLM3 and Qwen3.' }))));
  const drawService = () => { serviceFields.hidden = service.value === 'none'; };
  drawService();

  // a convenience: a new service brings its usual address and model, unless you typed your own. Never the key.
  // "Your own" is anything that is not empty and not one of the services' usual values.
  const usual = (name) => Object.values(suggested).map((values) => values[name] || '');
  service.addEventListener('change', () => {
    const next = suggested[service.value] || {};
    if (!address.value || usual('base_url').includes(address.value)) address.value = next.base_url || '';
    if (!model.value || usual('model').includes(model.value)) model.value = next.model || '';
    // a saved key belongs to the service it was saved for: it is never carried along to another one
    if (service.value !== 'none' && service.value !== provider && key.value.startsWith('\u2022')) key.value = '';
    drawService();
  });

  async function check() {
    checkButton.disabled = true;
    result.textContent = '';
    const saved = await saveSettings({ ai: {
      provider: service.value, base_url: address.value, model: model.value, api_key: key.value, system_prefix: prefix.value,
    } });
    const off = saved.ok && service.value === 'none';
    const answer = saved.ok && !off ? await post('/settings/check') : saved;
    if (!ctx.alive()) return;
    checkButton.disabled = false;
    if (saved.ok && saved.data.ai) key.value = saved.data.ai.api_key ?? key.value;
    drawVoice();
    if (off) {
      result.textContent = 'Saved. AI features are off.';
      return;
    }
    const found = answer.data || {};
    if (!answer.ok || !found.ok) {
      result.textContent = `Connection failed: ${found.error || answer.error || 'no answer'}`;
      return;
    }
    result.textContent = 'Connected and saved';
    const names = Array.isArray(found.models) ? found.models : [];
    models.replaceChildren(...names.map((value) => h('option', { value })));
    model.setAttribute('list', models.id);
    if (names.length) result.textContent += ` \u00b7 ${names.length} models available`;
  }

  // sounds and reactions: kept by this browser. A press plays the chime, so the choice can be heard.
  const soundButtons = [['off', 'Off'], ['cues', 'Cues'], ['room', 'Cues + room']].map(([value, text]) => h('button', {
    type: 'button', text, data: { value }, 'aria-pressed': String(soundMode() === value),
    onclick: () => {
      setSoundMode(value);
      soundButtons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === value)));
      chime();
    },
  }));
  const reactBox = h('input', { type: 'checkbox', id: 'reactions', checked: reactionsOn(), onchange: () => setReactions(reactBox.checked) });

  drawVoice();
  const page = h('div', { class: 'page narrow settings' },
    h('h1', { text: 'Settings' }),
    h('section', {},
      h('h2', { text: 'Friend' }),
      h('div', { class: 'choices' }, friendButtons, h('a', { class: 'link', href: '#pick', text: 'See them all' })), friendNote,
      h('h3', { class: 'speaks-head', text: 'Friend speaks' }),
      h('div', { class: 'seg speaks', role: 'group', 'aria-label': 'Friend speaks' }, speakButtons),
      h('p', { class: 'faint below', text: 'Chinese needs an AI service' })),
    h('section', {},
      h('h2', { text: 'Voice' }),
      h('label', { class: 'check', for: 'voice' }, voiceBox, h('span', { text: 'Read the friend\u2019s lines out loud' })),
      voiceNote, voiceCard),
    h('section', {},
      h('h2', { text: 'AI service' }),
      h('div', { class: 'ai-card ai-service' },
        h('p', { class: 'faint', text: 'Your explanations go only to the service you set here. Without one, Ducklet uses its built-in rules.' }),
        field(service, 'Service'),
        serviceFields,
        h('div', { class: 'check-row' }, checkButton, result),
        models)),
    h('section', {},
      h('h2', { text: 'Sounds' }),
      h('div', { class: 'seg', role: 'group', 'aria-label': 'Sounds' }, soundButtons),
      h('label', { class: 'check', for: 'reactions' }, reactBox, h('span', { text: 'Listening reactions' }))));
  view.append(page);
  return null;
}
