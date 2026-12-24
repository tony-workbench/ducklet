// Settings: the friend, the voice, the AI service, the sounds. In the recorded demo only what can change there is
// shown: the friend and the sounds.

import { app, friendName, isDemo, loadSettings, saveSettings } from './api.js';
import { h, trouble } from './dom.js';
import { reactionsOn, setReactions } from './reactions.js';
import { aiCard } from './settings-ai.js';
import { checkbox, choices } from './settings-parts.js';
import { voiceCard } from './settings-voice.js';
import { chime, setSoundMode, soundMode } from './sounds.js';
import { settings as words } from './strings-more.js';

const section = (title, ...kids) => h('section', {}, h('h2', { text: title }), kids);

const portrait = (id) =>
  h(
    'span',
    { class: 'portrait', data: { friend: id } },
    h('img', { alt: '', src: `assets/cards/${id}.webp`, loading: 'lazy', draggable: 'false' }),
  );

function friendSection() {
  const note = h('p', { class: 'note', role: 'status' });
  const save = async (body) => {
    const saved = await saveSettings(body);
    note.textContent = saved.ok ? '' : saved.error;
  };
  const buttons = Object.keys(app.friends).map((id) =>
    h(
      'button',
      {
        type: 'button',
        class: 'choice',
        data: { id },
        onclick: async () => {
          await save({ friend: id });
          draw();
        },
      },
      portrait(id),
      h('span', { text: friendName(id) }),
    ),
  );
  const draw = () => buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.id === app.friend)));
  draw();
  // what the friend speaks; the lesson stays English
  const speaks = choices(
    words.speaks,
    words.languages,
    () => app.speaks,
    (value) => save({ speak: value }),
  );
  return section(
    words.friend,
    h('div', { class: 'choices' }, buttons, h('a', { class: 'link', href: '#pick', text: words.seeAll })),
    note,
    isDemo ? null : [h('h3', { text: words.speaks }), speaks, h('p', { class: 'faint below', text: words.speaksHint })],
  );
}

function voiceSection(data, ctx) {
  const note = h('p', { class: 'check-why', role: 'status' });
  const read = checkbox('voice', app.voice, words.readOut, async () => {
    const saved = await saveSettings({ voice: read.box.checked });
    read.box.checked = !!app.voice;
    draw(saved.ok ? '' : saved.error);
  });
  function draw(failed = '') {
    read.box.disabled = !app.canTalk;
    note.textContent = app.canTalk ? failed : words.needsVoice;
    note.hidden = !note.textContent;
  }
  draw();
  const el = section(words.voice, read.el, note, voiceCard(data, ctx, draw));
  return { el, draw };
}

/** Kept by this browser. A press plays the chime, so the choice can be heard. */
function soundSection() {
  const modes = choices(words.sounds, words.soundModes, soundMode, (value) => {
    setSoundMode(value);
    chime();
  });
  const react = checkbox('reactions', reactionsOn(), words.reactions, () => setReactions(react.box.checked));
  return section(words.sounds, modes, isDemo ? null : react.el);
}

export async function settingsScreen(view, _arg, ctx) {
  const r = await loadSettings();
  if (!ctx.alive()) return null;
  if (!r.ok) {
    view.append(trouble(r));
    return null;
  }
  const damaged = r.data.damaged || [];
  const page = h(
    'div',
    { class: 'page narrow settings' },
    h('h1', { text: words.title }),
    damaged.length ? h('p', { class: 'note damaged', role: 'status', text: words.damaged(damaged) }) : null,
    friendSection(),
  );
  if (!isDemo) {
    const voice = voiceSection(r.data, ctx);
    page.append(voice.el, section(words.ai, aiCard(r.data.ai, ctx, voice.draw)));
  }
  page.append(soundSection());
  view.append(page);
  return null;
}
