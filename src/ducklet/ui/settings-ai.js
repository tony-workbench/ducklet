// Settings, the AI service: Service, Address, Model, API key, System prompt prefix, and one small request that
// checks them.

import { post, saveSettings } from './api.js';
import { h } from './dom.js';
import { button, working } from './parts.js';
import { advanced, field, select, textInput } from './settings-parts.js';
import { settings as words } from './strings-more.js';

const MASK = '•'; // a saved key comes back as these

/** A new service brings its usual address and model, unless the learner typed their own: "their own" is anything
 *  that is not empty and not one of the services' usual values. A pure function. */
export function nextValue(current, name, service, suggested) {
  const usual = Object.values(suggested).map((values) => values[name] || '');
  return !current || usual.includes(current) ? suggested[service]?.[name] || '' : current;
}

/** What became of "Check Connection & Save", in one line. */
function outcome(answer, off) {
  if (off) return words.savedOff;
  const found = answer.data || {};
  if (!answer.ok || !found.ok) return words.failed(found.error || answer.error || words.noAnswer);
  const models = Array.isArray(found.models) ? found.models.length : 0;
  return models ? `${words.connected} · ${words.models(models)}` : words.connected;
}

/** The services that can be used here: the claude program only when it is on this computer. */
const offered = (ai) => words.services.filter(([id]) => id !== 'claude-cli' || ai.offered?.includes(id));

function layFields(ai) {
  const f = {
    service: select('provider', offered(ai), ai.provider || (ai.service === 'gemini' ? 'gemini' : 'none')),
    address: textInput('base_url', ai.base_url),
    model: textInput('model', ai.model),
    key: textInput('api_key', ai.api_key ?? '', 'password'),
    prefix: textInput('system_prefix', ai.system_prefix),
    models: h('datalist', { id: 'modelList' }),
  };
  f.claude = h('p', { class: 'faint', text: words.claudeNote });
  const address = field(f.address, words.address);
  const key = field(f.key, words.key, h('p', { class: 'faint', text: words.keyNote }));
  const more = advanced(field(f.prefix, words.prefix, h('p', { class: 'faint', text: words.prefixNote })));
  f.withKey = [address, key, more]; // the claude program has none of these
  f.rest = h('div', { class: 'form' }, f.claude, address, field(f.model, words.model), key, more);
  return f;
}

/** With AI features off there is no address, model or key to fill in; the claude program needs only a model. */
function showFields(f) {
  const service = f.service.value;
  f.rest.hidden = service === 'none';
  f.claude.hidden = service !== 'claude-cli';
  for (const part of f.withKey) part.hidden = service === 'claude-cli';
}

/** `changed` runs after a save: a voice may have come or gone. */
export function aiCard(ai, ctx, changed) {
  const f = layFields(ai);
  const saved = { service: f.service.value }; // the service the saved key belongs to
  const suggested = ai.suggested || {};
  const result = h('span', { class: 'check-result', role: 'status' });
  const go = button({ size: 'small', text: words.check, onclick: save });
  const isOff = () => f.service.value === 'none';
  const draw = () => showFields(f);
  f.service.addEventListener('change', () => {
    f.address.value = nextValue(f.address.value, 'base_url', f.service.value, suggested);
    f.model.value = nextValue(f.model.value, 'model', f.service.value, suggested);
    // a saved key belongs to the service it was saved for: it is never carried along to another one
    if (!isOff() && f.service.value !== saved.service && f.key.value.startsWith(MASK)) f.key.value = '';
    draw();
  });
  draw();

  async function save() {
    go.disabled = true;
    result.textContent = '';
    const restore = working(go, isOff() ? words.saving : words.checking);
    const sent = { service: f.service.value, key: f.key.value };
    const kept = await saveSettings({
      ai: {
        provider: sent.service,
        base_url: f.address.value,
        model: f.model.value,
        api_key: sent.key,
        system_prefix: f.prefix.value,
      },
    });
    const off = kept.ok && sent.service === 'none';
    const answer = kept.ok && !off ? await post('/settings/check') : kept;
    if (!ctx.alive()) return;
    go.disabled = false;
    restore();
    const same = f.service.value === sent.service;
    if (kept.ok) {
      saved.service = sent.service;
      // a key typed during the check stays; the one just saved comes back masked, and only to its own service
      if (f.key.value === sent.key) f.key.value = same ? (kept.data.ai?.api_key ?? sent.key) : '';
    }
    changed();
    if (!same) return; // what was found is about the service chosen before
    result.textContent = outcome(answer, off);
    const names = Array.isArray(answer.data?.models) ? answer.data.models : [];
    f.models.replaceChildren(...names.map((value) => h('option', { value })));
    if (names.length) f.model.setAttribute('list', f.models.id);
  }

  return h(
    'div',
    { class: 'settings-card ai-service' },
    h('p', { class: 'faint', text: words.aiNote }),
    field(f.service, words.service),
    f.rest,
    h('div', { class: 'check-row' }, go, result),
    f.models,
  );
}
