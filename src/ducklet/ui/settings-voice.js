// Settings, the voice service: Gemini with the key of the AI service, or ElevenLabs with its own.

import { post, saveSettings, voiceSettings } from './api.js';
import { h } from './dom.js';
import { button, working } from './parts.js';
import { checkbox, field, select, textInput } from './settings-parts.js';
import { settings as words } from './strings-more.js';

/** What became of "Check & Save", in one line. `answer` is null when there was nothing to check. */
function outcome(saved, answer) {
  if (!saved.ok) return saved.error;
  if (!answer) return words.saved;
  if (!answer.ok || !answer.data.ok) return words.keyFailed(answer.data.error || answer.error || words.noAnswer);
  return [words.connected, answer.data.note].filter(Boolean).join(' · ');
}

/** `changed` runs after a save: a voice may have come or gone. */
export function voiceCard(data, ctx, changed) {
  const now = voiceSettings(data);
  const service = select('voice_service', words.voiceServices, now.voice_service || 'gemini');
  const key = textInput('elevenlabs_key', now.elevenlabs_key, 'password');
  const denoise = checkbox('denoise', now.denoise, words.denoise);
  const eleven = h(
    'div',
    { class: 'form' },
    field(key, words.elevenKey),
    denoise.el,
    h('p', { class: 'faint', text: words.elevenNote }),
  );
  const result = h('span', { class: 'check-result', role: 'status' });
  const go = button({ kind: 'secondary', size: 'small', text: words.checkSave, onclick: save });
  const isEleven = () => service.value === 'elevenlabs';
  const draw = () => {
    eleven.hidden = !isEleven();
  };
  service.addEventListener('change', draw);
  draw();

  async function save() {
    go.disabled = true;
    result.textContent = '';
    const restore = working(go, isEleven() ? words.checking : words.saving);
    const sent = key.value;
    const saved = await saveSettings({
      voice_settings: { voice_service: service.value, elevenlabs_key: sent, denoise: denoise.box.checked },
    });
    const answer = saved.ok && isEleven() ? await post('/settings/check/elevenlabs') : null;
    if (!ctx.alive()) return;
    go.disabled = false;
    restore();
    changed();
    // the key just saved comes back masked; one typed during the check stays
    if (saved.ok && key.value === sent) key.value = voiceSettings(saved.data).elevenlabs_key ?? sent;
    result.textContent = outcome(saved, answer);
  }

  return h(
    'div',
    { class: 'settings-card' },
    field(service, words.voiceService),
    eleven,
    h('div', { class: 'check-row' }, go, result),
  );
}
