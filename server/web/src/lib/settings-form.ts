import type { ConnectionResult, Preset, Settings, SettingsUpdate, WeatherCity } from './settings.ts';
import type { KeySource } from './status.ts';
import type { Message } from './message.ts';

export const OTHER = '__other__'; // select value for "Other…": the name is typed by hand

export type Form = { language: string; speech_language: string; base_url: string; model: string; api_key: string; city: string };

export const FIELD_ERRORS: Record<string, string> = {
  language: 'Choose English or Italian.',
  speech_language: 'Choose Automatic, Italian or English.',
  'llm.base_url': 'Enter an http or https address, without user name, query or fragment.',
  'llm.model': 'Enter a model name of 1 to 200 characters.',
  'llm.api_key': 'Keys are printable ASCII without spaces, up to 500 characters.',
  weather: 'Pick a city from the search results.',
  'weather.city': 'Pick a city from the search results.',
};

export const CONNECTION_TEXT: Record<ConnectionResult['result'], string> = {
  ok: 'Connection works',
  key_rejected: 'The provider rejected the key',
  unreachable: 'Cannot reach the provider at this address',
  model_not_found: "Connected, but this model is not in the provider's list",
};

export function normalizeUrl(url: string) {
  return url.trim().replace(/\/+$/, '');
}

export function providerFor(url: string, presets: Preset[]) {
  const u = normalizeUrl(url);
  const hit = presets.find((p) => normalizeUrl(p.base_url) === u);
  return hit ? hit.id : 'custom';
}

export function cityTyped(form: Form, saved: Settings, picked: WeatherCity | null) {
  return form.city.trim() !== (picked ? picked.city : saved.weather.city);
}

export function isDirty(form: Form, saved: Settings, picked: WeatherCity | null) {
  return (
    form.language !== saved.language ||
    form.speech_language !== saved.speech_language ||
    normalizeUrl(form.base_url) !== normalizeUrl(saved.llm.base_url) ||
    form.model.trim() !== saved.llm.model.trim() ||
    form.api_key.trim() !== '' ||
    picked !== null ||
    cityTyped(form, saved, picked)
  );
}

// Saving a new address without a new key would send the saved key to another provider, so it is deleted.
export function deletesSavedKey(form: Form, saved: Settings) {
  const source: KeySource = saved.llm.key ? saved.llm.key.source : 'none';
  return (
    form.api_key.trim() === '' &&
    (source === 'db' || source === 'unreadable') &&
    normalizeUrl(form.base_url) !== normalizeUrl(saved.llm.base_url)
  );
}

export function buildUpdate(form: Form, saved: Settings, picked: WeatherCity | null): SettingsUpdate {
  const body: SettingsUpdate = {};
  const url = normalizeUrl(form.base_url);
  const model = form.model.trim();
  const key = form.api_key.trim();
  if (form.language !== saved.language) body.language = form.language;
  if (form.speech_language !== saved.speech_language) body.speech_language = form.speech_language;
  if (url !== normalizeUrl(saved.llm.base_url) || model !== saved.llm.model.trim() || key) {
    body.llm = key ? { base_url: url, model, api_key: key } : { base_url: url, model };
  }
  if (picked) body.weather = picked;
  return body;
}

export function keyText(source: KeySource, last4: string | null): Message {
  if (source === 'db') return ['', last4 ? 'Saved key ending in ' + last4 : 'Saved key'];
  if (source === 'env') return ['', 'Using the key from .env'];
  if (source === 'unreadable') {
    return ['failed', 'The saved key cannot be read, because SECRET_KEY changed. Enter the key again.'];
  }
  if (source === 'not_needed') return ['info', 'Not needed for this provider'];
  return ['warning', 'No API key saved'];
}

// extra: the chosen model when the lists do not have it, so loading a list never changes the choice.
export function modelGroups(chosen: string, recommended: string[], listed: string[]) {
  const others = listed.filter((m) => !recommended.includes(m));
  const extra = chosen && chosen !== OTHER && !recommended.includes(chosen) && !others.includes(chosen) ? chosen : null;
  return { extra, recommended, others };
}
