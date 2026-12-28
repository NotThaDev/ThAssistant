// ThAssistant configuration page. No framework: tsc compiles this file to app.js in the Docker build.
// Server data is untrusted: only createElement, textContent and replaceChildren are used.

// ---- API types: keep them equal to the responses in server/app/api.py ----

type KeySource = 'db' | 'env' | 'none' | 'unreadable' | 'not_needed';

interface Status {
  db: 'ok' | 'error';
  key_source: KeySource | null; // null when the DB is down
  last_answer_at: string | null;
}

interface Preset {
  id: string;
  name: string;
  base_url: string;
  models: string[];
  needs_key: boolean;
  tested: boolean;
}

interface WeatherCity {
  city: string;
  lat: number;
  lon: number;
}

interface Settings {
  language: string;
  speech_language: string;
  llm: { base_url: string; model: string; key: { source: KeySource; last4: string | null } };
  weather: WeatherCity;
  presets: Preset[];
}

interface SettingsUpdate {
  language?: string;
  speech_language?: string;
  llm?: { base_url: string; model: string; api_key?: string | null }; // null removes the saved key
  weather?: WeatherCity;
}

interface ModelList {
  result: 'ok' | 'key_rejected' | 'unreachable';
  models: string[];
  key_sent: boolean;
}

interface ConnectionResult {
  result: ModelList['result'] | 'model_not_found';
  key_sent: boolean;
}

interface City {
  name: string;
  region: string | null;
  country: string | null;
  lat: number;
  lon: number;
}

interface Device {
  id: string;
  last_seen: string;
}

interface BoardLive {
  volume: number;
  brightness: number;
  battery: number | null;
  rssi: number | null;
  firmware: string;
  timer: number | null; // seconds left; 0 = time is over; null = no timer
  ringing: boolean;
  awake: boolean;
}

interface Board {
  id: string;
  created_at: string;
  last_seen: string | null;
  live: BoardLive | null; // null = not connected
}

type Command =
  | { volume: number }
  | { brightness: number }
  | { wake: true }
  | { sleep: true }
  | { stop_ringing: true }
  | { dashboard: 'meteo' | 'orologio' | 'none' };

interface Turn {
  id: number;
  created_at: string;
  question: string | null;
  tools: { name: string; arguments: string; result: string | null }[];
  answer: string | null;
  source: 'ai' | 'local' | null;
}

const SOURCE_LABELS: Record<string, string> = { ai: 'AI', local: 'Local' };

interface History {
  turns: Turn[];
  next_before: number | null;
}

interface UsageRow {
  requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number | null; // null = no known price
  cost_partial: boolean;
}

interface Usage {
  today: UsageRow;
  last_30_days: UsageRow;
  days: (UsageRow & { date: string })[];
  remaining_requests: number | null;
}

// ---- Page types and constants ----------------------------------------

type Tab = 'status' | 'board' | 'settings' | 'history' | 'usage';
type Kind = 'ok' | 'warning' | 'failed' | 'info';
type Message = [kind: Kind | '', text: string]; // no kind: plain text

// Elements used as more than a plain HTMLElement.
interface Elements {
  'api-key': HTMLInputElement;
  'base-url': HTMLInputElement;
  'board-brightness': HTMLInputElement;
  'board-clock': HTMLButtonElement;
  'board-close': HTMLButtonElement;
  'board-open-settings': HTMLButtonElement;
  'board-select': HTMLSelectElement;
  'board-send': HTMLButtonElement;
  'board-sleep': HTMLButtonElement;
  'board-stop': HTMLButtonElement;
  'board-text': HTMLInputElement;
  'board-volume': HTMLInputElement;
  'board-wake': HTMLButtonElement;
  'board-weather': HTMLButtonElement;
  'boards-heading': HTMLHeadingElement;
  'city-query': HTMLInputElement;
  'city-search': HTMLButtonElement;
  device: HTMLSelectElement;
  'history-more': HTMLButtonElement;
  language: HTMLSelectElement;
  'speech-language': HTMLSelectElement;
  'login-password': HTMLInputElement;
  'login-submit': HTMLButtonElement;
  model: HTMLSelectElement;
  'model-custom': HTMLInputElement;
  pair: HTMLButtonElement;
  'pair-code': HTMLInputElement;
  provider: HTMLSelectElement;
  'refresh-models': HTMLButtonElement;
  'remove-key': HTMLButtonElement;
  save: HTMLButtonElement;
  'sign-out': HTMLButtonElement;
  'status-refresh': HTMLButtonElement;
  'test-connection': HTMLButtonElement;
}

const TABS: Tab[] = ['status', 'board', 'settings', 'history', 'usage'];
const ICONS: Record<Kind, string> = { ok: '✓', warning: '⚠', failed: '✕', info: 'i' };
const MESSAGES: Record<string, string> = {
  wrong_password: 'Wrong password',
  too_many_attempts: 'Too many attempts, try again in a minute',
  login_disabled: 'Sign-in is disabled. Set ADMIN_PASSWORD in server/.env and restart the server.',
  bad_secret_key: 'SECRET_KEY is missing or not valid. Set it in server/.env (see .env.example) and restart the server.',
  db_unavailable: 'The database is not reachable.',
  city_search_unavailable: 'City search is not available right now.',
  invalid_input: 'Some fields are not valid.',
  board_offline: 'The board is not connected. Check that it is on.',
  weather_unavailable: 'The weather is not available right now.',
};
const CONNECTION_TEXT: Record<ConnectionResult['result'], string> = {
  ok: 'Connection works',
  key_rejected: 'The provider rejected the key',
  unreachable: 'Cannot reach the provider at this address',
  model_not_found: "Connected, but this model is not in the provider's list",
};
const KEY_TEXT: Record<KeySource, Message> = {
  db: ['ok', 'Saved on this page'],
  env: ['ok', 'From .env'],
  not_needed: ['info', 'Not needed'],
  none: ['failed', 'Missing'],
  unreadable: ['failed', 'Unreadable'],
};
// Form field -> input id, error id, and the text shown for a 422 on that field.
const FIELDS: Record<string, { input: string | null; err: string; text: string }> = {
  language: { input: 'language', err: 'err-language', text: 'Choose English or Italian.' },
  speech_language: { input: 'speech-language', err: 'err-speech-language', text: 'Choose Automatic, Italian or English.' },
  'llm.base_url': { input: 'base-url', err: 'err-base-url', text: 'Enter an http or https address, without user name, query or fragment.' },
  'llm.model': { input: 'model', err: 'err-model', text: 'Enter a model name of 1 to 200 characters.' },
  'llm.api_key': { input: 'api-key', err: 'err-api-key', text: 'Keys are printable ASCII without spaces, up to 500 characters.' },
  weather: { input: 'city-query', err: 'err-weather', text: 'Pick a city from the search results.' },
  'weather.city': { input: null, err: 'err-weather', text: 'Pick a city from the search results.' },
};

const OTHER = '__other__'; // select value for "Other…": the name is typed by hand

interface Baseline {
  language: string;
  speech_language: string;
  base_url: string;
  model: string;
  city: string;
}

interface State {
  signedIn: boolean;
  status: Status | null;
  settings: Settings | null;
  presets: Preset[];
  baseline: Baseline | null;
  models: string[]; // listed by the provider in the form
  pendingCity: WeatherCity | null;
  nextBefore: number | null;
}

const state: State = {
  signedIn: false,
  status: null,
  settings: null,
  presets: [],
  baseline: null,
  models: [],
  pendingCity: null,
  nextBefore: null,
};
const seqs: Record<string, number> = {};

function $<K extends keyof Elements>(id: K): Elements[K];
function $(id: string): HTMLElement;
function $(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error('No element with id ' + id);
  return el;
}

class ApiFailure extends Error {
  constructor(
    readonly status: number, // 0 = the server did not answer
    readonly code: string,
    readonly fields: string[] = [],
  ) {
    super(code);
  }
}

function make<K extends keyof HTMLElementTagNameMap>(tag: K, text = '', className = ''): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label: string, className = 'secondary') {
  const b = make('button', label, className);
  b.type = 'button';
  return b;
}

function busy(btn: HTMLButtonElement, on: boolean) {
  btn.disabled = on;
}

// Shows a message with an icon and text. An empty kind clears the element.
function say(el: HTMLElement, kind: Kind | '', text: string) {
  el.dataset.kind = kind;
  if (!kind) {
    el.textContent = text;
    return;
  }
  const icon = make('span', ICONS[kind], 'icon');
  icon.setAttribute('aria-hidden', 'true');
  el.replaceChildren(icon, document.createTextNode(' ' + text));
}

// Same as say(), but a repeated text is not written again: a live region would announce it every poll.
function sayChanged(el: HTMLElement, kind: Kind | '', text: string) {
  const shown = kind ? ICONS[kind] + ' ' + text : text;
  if (el.textContent !== shown) say(el, kind, text);
}

// Text behind the info icon next to a label. No text, no icon.
function setInfo(name: 'model' | 'key', text: string) {
  $(name + '-tip').textContent = text;
  $(name + '-info').hidden = !text;
}

let snackTimer: number | undefined;

// Success only: errors stay next to the field until they are solved.
function snack(text: string) {
  clearTimeout(snackTimer);
  say($('snackbar'), 'ok', text);
  snackTimer = setTimeout(() => $('snackbar').replaceChildren(), 5000);
}

// Each call starts a new request for `key`; older responses check it and stop.
function ticket(key: string) {
  seqs[key] = (seqs[key] || 0) + 1;
  return isCurrent(key, seqs[key]);
}

function isCurrent(key: string, n: number) {
  return () => seqs[key] === n;
}

function normalizeUrl(url: string) {
  return url.trim().replace(/\/+$/, '');
}

function formatDate(value: string) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

function errorText(err: unknown) {
  if (!(err instanceof ApiFailure)) {
    console.error(err); // a bug in this page, not an answer from the server
    return 'Something went wrong. Reload the page.';
  }
  if (err.status === 0) return 'Cannot reach the server.';
  return MESSAGES[err.code] || 'Request failed (' + err.status + ').';
}

async function api<T = void>(method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch (_) {
    throw new ApiFailure(0, 'network');
  }
  if (res.status === 401 && path !== '/api/login') expireSession();
  if (res.ok) {
    if (res.status === 204) return undefined as T;
    try {
      return await res.json();
    } catch (_) {
      throw new ApiFailure(res.status, 'bad_response');
    }
  }
  let data = null;
  try {
    data = await res.json();
  } catch (_) {
    // Not JSON: keep the generic code.
  }
  const code = data && typeof data.error === 'string' ? data.error : 'http_' + res.status;
  const fields = data && Array.isArray(data.fields) ? data.fields.filter((f: unknown) => typeof f === 'string') : [];
  throw new ApiFailure(res.status, code, fields);
}

function expireSession() {
  if (!state.signedIn) return;
  showLogin('Session expired. Sign in again.');
}

function showView(name: 'boot' | 'login' | 'app') {
  for (const v of ['boot', 'login', 'app']) $(v + '-view').hidden = v !== name;
}

function showLogin(notice: string) {
  state.signedIn = false;
  stopBoardPolling();
  $('login-password').value = '';
  $('api-key').value = '';
  say($('login-error'), '', '');
  say($('login-notice'), notice ? 'info' : '', notice);
  showView('login');
}

async function boot() {
  showView('boot');
  $('boot-retry').hidden = true;
  say($('boot-message'), '', 'Loading...');
  try {
    state.status = await api<Status>('GET', '/api/status');
    state.signedIn = true;
    showView('app');
    renderBanners();
    openTab(tabFromHash(), { push: false });
  } catch (err) {
    if (err instanceof ApiFailure && err.status === 401) {
      showLogin('');
      return;
    }
    say($('boot-message'), 'failed', errorText(err));
    $('boot-retry').hidden = false;
  }
}

// ---- Tabs -------------------------------------------------------------

function isTab(name: string): name is Tab {
  return (TABS as string[]).includes(name);
}

function tabFromHash(): Tab {
  const name = location.hash.slice(1);
  return isTab(name) ? name : 'status';
}

function openTab(name: Tab, { push = true, focus = false } = {}) {
  const hash = '#' + name;
  if (location.hash !== hash) {
    if (push) history.pushState(null, '', hash);
    else history.replaceState(null, '', hash);
  }
  for (const t of TABS) {
    const selected = t === name;
    const tab = $('tab-' + t);
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $('panel-' + t).hidden = !selected;
  }
  if (focus) $('tab-' + name).focus();
  say($('app-message'), '', '');
  if (name !== 'board') stopBoardPolling();
  loaders[name]();
}

const loaders: Record<Tab, () => void> = {
  status: () => loadStatus(),
  board: () => pollBoard(),
  // Keep unsaved form edits: the form is not refilled while it is dirty.
  settings: () => {
    loadBoards();
    if (!isDirty()) loadSettings();
  },
  history: () => loadHistory(),
  usage: () => loadUsage(),
};

// ---- Status and banners ----------------------------------------------

async function loadStatus() {
  const current = ticket('status');
  const btn = $('status-refresh');
  busy(btn, true);
  try {
    const status = await api<Status>('GET', '/api/status');
    if (!current()) return;
    state.status = status;
    renderStatus();
    renderBanners();
    say($('status-message'), '', '');
  } catch (err) {
    if (current()) say($('status-message'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

function renderStatus() {
  const s = state.status;
  if (!s) return;
  if (s.db === 'ok') say($('st-db'), 'ok', 'Connected');
  else if (s.db === 'error') say($('st-db'), 'failed', 'Not reachable');
  else say($('st-db'), 'info', 'Unknown');
  const [kind, text] = s.key_source ? KEY_TEXT[s.key_source] : (['info', 'Unknown'] as const);
  say($('st-key'), kind, text);
  if (s.last_answer_at) say($('st-last'), 'info', formatDate(s.last_answer_at));
  else say($('st-last'), 'info', s.db === 'ok' ? 'No answers yet' : 'Unknown');
}

function renderBanners() {
  const s = state.status;
  const items: [kind: Kind, text: string, action: boolean][] = [];
  if (s) {
    if (s.key_source === 'none') items.push(['warning', 'No API key. Tha cannot answer until you add one.', true]);
    else if (s.key_source === 'unreadable') {
      items.push(['failed', 'The saved API key cannot be read, because SECRET_KEY changed. Enter the key again.', true]);
    }
    if (s.db === 'error') items.push(['failed', 'The database is not reachable.', false]);
  }
  $('banners').replaceChildren(...items.map(([kind, text, action]) => {
    const div = make('div', '', 'banner');
    div.dataset.kind = kind;
    const p = make('p');
    say(p, kind, text);
    div.append(p);
    if (action) {
      const b = button('Open settings');
      b.addEventListener('click', () => openTab('settings', { push: true }));
      div.append(b);
    }
    return div;
  }));
}

// ---- Settings ----------------------------------------------------------

function readForm() {
  return {
    language: $('language').value,
    speech_language: $('speech-language').value,
    base_url: $('base-url').value,
    model: getModel(),
    api_key: $('api-key').value.trim(),
  };
}

function isDirty() {
  if (!state.baseline) return false;
  const f = readForm();
  return (
    f.language !== state.baseline.language ||
    f.speech_language !== state.baseline.speech_language ||
    normalizeUrl(f.base_url) !== normalizeUrl(state.baseline.base_url) ||
    f.model.trim() !== state.baseline.model.trim() ||
    f.api_key !== '' ||
    state.pendingCity !== null ||
    cityTyped(state.baseline)
  );
}

// True when the city field holds text that is neither the saved city nor a chosen result.
function cityTyped(baseline: Baseline) {
  const known = state.pendingCity ? state.pendingCity.city : baseline.city;
  return $('city-query').value.trim() !== known;
}

function presetById(id: string) {
  return state.presets.find((p) => p.id === id) || null;
}

function providerFor(url: string) {
  const u = normalizeUrl(url);
  const hit = state.presets.find((p) => normalizeUrl(p.base_url) === u);
  return hit ? hit.id : 'custom';
}

function getModel() {
  return $('model').value === OTHER ? $('model-custom').value.trim() : $('model').value;
}

// The chosen model is always an option, so loading a list never changes the choice.
function renderModels(chosen: string) {
  const select = $('model');
  const option = (value: string, text = value) => {
    const o = make('option', text);
    o.value = value;
    return o;
  };
  const group = (label: string, models: string[]) => {
    const g = make('optgroup');
    g.label = label;
    g.append(...models.map((m) => option(m)));
    return g;
  };
  const preset = presetById($('provider').value);
  const recommended = (preset && preset.models) || [];
  const others = state.models.filter((m) => !recommended.includes(m));
  const nodes: HTMLElement[] = [];
  if (!chosen) nodes.push(option('', 'Choose a model'));
  else if (chosen !== OTHER && !recommended.includes(chosen) && !others.includes(chosen)) nodes.push(option(chosen));
  if (recommended.length) nodes.push(group('Recommended', recommended));
  if (others.length) nodes.push(group('From the provider', others));
  nodes.push(option(OTHER, 'Other…'));
  select.replaceChildren(...nodes);
  select.value = chosen;
  $('model-custom-field').hidden = chosen !== OTHER;
}

// A typed key is sent only when asked: after a provider change it may belong to the previous one.
async function loadModels({ typedKey = false, announce = false } = {}) {
  const current = ticket('models');
  const btn = $('refresh-models');
  const out = $('model-status');
  const f = readForm();
  const body: { base_url: string; api_key?: string } = { base_url: normalizeUrl(f.base_url) };
  if (typedKey && f.api_key) body.api_key = f.api_key;
  if (!body.base_url) {
    say(out, '', '');
    busy(btn, false);
    return;
  }
  busy(btn, true);
  setInfo('model', '');
  say(out, 'info', 'Loading models…');
  try {
    const r = await api<ModelList>('POST', '/api/models', body);
    if (!current()) return;
    state.models = Array.isArray(r.models) ? r.models.filter((m) => typeof m === 'string') : [];
    renderModels($('model').value);
    if (r.result === 'ok' && state.models.length) {
      const text = state.models.length + ' models from the provider';
      say(out, '', '');
      setInfo('model', text);
      if (announce) snack(text);
    }
    else if (r.result === 'ok') say(out, 'info', 'The provider lists no models. Choose Other… and type the name.');
    else if (r.result === 'key_rejected') {
      say(out, 'warning', r.key_sent ? 'The provider rejected the key.' : "Enter the API key to load the provider's models.");
    } else say(out, 'warning', 'Cannot load the list. Choose Other… to type a name.');
  } catch (err) {
    if (current()) say(out, 'failed', errorText(err));
  } finally {
    if (current()) busy(btn, false);
  }
}

function buildProviders() {
  const options = state.presets.map((p) => {
    const o = make('option', p.name + (p.tested ? '' : ' (not tested yet)'));
    o.value = p.id;
    return o;
  });
  const custom = make('option', 'Custom');
  custom.value = 'custom';
  $('provider').replaceChildren(...options, custom);
}

function keyText(source: KeySource, last4: string | null): Message {
  if (source === 'db') return ['', last4 ? 'Saved key ending in ' + last4 : 'Saved key'];
  if (source === 'env') return ['', 'Using the key from .env'];
  if (source === 'unreadable') {
    return ['failed', 'The saved key cannot be read, because SECRET_KEY changed. Enter the key again.'];
  }
  if (source === 'not_needed') return ['info', 'Not needed for this provider'];
  return ['warning', 'No API key saved'];
}

// True when saving this form would delete the stored key (URL changed, no new key typed).
function deletesSavedKey(f: ReturnType<typeof readForm>) {
  const s = state.settings;
  if (!s) return false;
  const source = s.llm.key ? s.llm.key.source : 'none';
  return (
    !f.api_key &&
    (source === 'db' || source === 'unreadable') &&
    normalizeUrl(f.base_url) !== normalizeUrl(s.llm.base_url)
  );
}

function applySettings(data: Settings) {
  state.settings = data;
  state.presets = Array.isArray(data.presets) ? data.presets : [];
  state.pendingCity = null;
  const baseUrl = data.llm.base_url || '';
  buildProviders();
  $('language').value = data.language;
  $('speech-language').value = data.speech_language;
  $('base-url').value = baseUrl;
  state.models = [];
  $('api-key').value = '';
  state.baseline = { language: data.language, speech_language: data.speech_language, base_url: baseUrl, model: data.llm.model || '', city: data.weather.city };
  $('city-query').value = data.weather.city;
  $('provider').value = providerFor(baseUrl);
  $('model-custom').value = '';
  renderModels(data.llm.model || '');
  loadModels();
  clearAllFields();
  $('city-results').replaceChildren();
  say($('city-message'), '', '');
  refreshSettings();
}

function refreshSettings() {
  const s = state.settings;
  if (s) {
    const f = readForm();
    const preset = presetById($('provider').value);
    const key = s.llm.key;
    const needsKey = !(preset && preset.needs_key === false);
    const hasKey = key.source === 'db' || key.source === 'env';
    const otherUrl = normalizeUrl(f.base_url) !== normalizeUrl(s.llm.base_url);
    let [kind, text] = keyText(key.source, key.last4);
    if (!needsKey) [kind, text] = ['info', 'Not needed for this provider'];
    else if (hasKey && otherUrl) [kind, text] = ['info', 'Enter the key for this provider'];
    // No kind: a plain fact about the key in use, so it goes behind the info icon.
    setInfo('key', kind ? '' : text);
    say($('key-status'), kind, kind ? text : '');
    // Dots stand for a key that is in use; the key itself never reaches the page.
    $('api-key').placeholder = needsKey && hasKey && !otherUrl ? '••••••••••••' : '';
    $('remove-key').hidden = !(key.source === 'db' || key.source === 'unreadable');
    const warn = deletesSavedKey(f);
    $('url-warning').hidden = !warn;
    say($('url-warning'), warn ? 'warning' : '', warn ? 'Saving this address deletes the saved key, so it is never sent to another provider.' : '');
  }
}

function needsKey() {
  const preset = presetById($('provider').value);
  return !(preset && preset.needs_key === false);
}

async function loadSettings() {
  const current = ticket('settings');
  try {
    const data = await api<Settings>('GET', '/api/settings');
    if (!current()) return;
    applySettings(data);
    say($('save-status'), '', '');
  } catch (err) {
    if (current()) say($('save-status'), 'failed', errorText(err));
  }
}

// Field errors from a 422: only field names come from the server, never the values.
function clearField(id: string) {
  for (const f of Object.values(FIELDS)) {
    if (f.input === id || f.err === id) {
      if (f.input) $(f.input).removeAttribute('aria-invalid');
      $(f.err).textContent = '';
      $(f.err).hidden = true;
    }
  }
}

function clearAllFields() {
  for (const f of Object.values(FIELDS)) clearField(f.err);
}

function markFields(fields: string[]) {
  let marked = false;
  for (const key of fields) {
    const f = FIELDS[key];
    if (!f) continue;
    if (f.input) $(f.input).setAttribute('aria-invalid', 'true');
    $(f.err).textContent = f.text;
    $(f.err).hidden = false;
    marked = true;
  }
  return marked;
}

function chooseCity(c: City, label: string, btn: HTMLButtonElement) {
  state.pendingCity = { city: c.name, lat: c.lat, lon: c.lon };
  $('city-query').value = c.name;
  for (const b of $('city-results').querySelectorAll('button')) {
    b.setAttribute('aria-pressed', String(b === btn));
  }
  clearField('err-weather');
  say($('save-status'), '', '');
  say($('city-message'), 'info', 'Selected: ' + label + '. Save to apply.');
  refreshSettings();
}

function renderCities(list: City[]) {
  const items = list.filter((c) => c && typeof c.name === 'string' && Number.isFinite(c.lat) && Number.isFinite(c.lon));
  $('city-results').replaceChildren(
    ...items.map((c) => {
      const label = [c.name, c.region, c.country].filter((v) => typeof v === 'string' && v).join(', ');
      const li = make('li');
      const b = button(label, 'choice');
      b.setAttribute('aria-pressed', 'false');
      b.addEventListener('click', () => chooseCity(c, label, b));
      li.append(b);
      return li;
    }),
  );
  return items.length;
}

async function searchCities() {
  const q = $('city-query').value.trim();
  const btn = $('city-search');
  if (q.length < 2 || q.length > 100) {
    say($('city-message'), 'failed', 'Enter 2 to 100 characters.');
    return;
  }
  const current = ticket('cities');
  busy(btn, true);
  try {
    const list = await api<City[]>('GET', '/api/cities?q=' + encodeURIComponent(q));
    if (!current()) return;
    const count = renderCities(Array.isArray(list) ? list : []);
    say($('city-message'), count ? 'info' : 'warning', count ? 'Choose a city.' : 'No city found.');
  } catch (err) {
    if (current()) say($('city-message'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

async function saveSettings(ev: SubmitEvent) {
  ev.preventDefault();
  if (!state.baseline) {
    loadSettings(); // the first load failed: retry instead of saving an unknown form
    return;
  }
  if (cityTyped(state.baseline)) {
    // A name alone has no coordinates: show the matches instead of saving a guess.
    markFields(['weather']);
    say($('save-status'), 'failed', 'Not saved. Choose the city from the results first.');
    $('city-query').focus();
    searchCities();
    return;
  }
  const f = readForm();
  const url = normalizeUrl(f.base_url);
  const model = f.model.trim();
  const body: SettingsUpdate = {};
  if (f.language !== state.baseline.language) body.language = f.language;
  if (f.speech_language !== state.baseline.speech_language) body.speech_language = f.speech_language;
  const urlChanged = url !== normalizeUrl(state.baseline.base_url);
  if (urlChanged || model !== state.baseline.model.trim() || f.api_key) {
    body.llm = { base_url: url, model };
    if (f.api_key) body.llm.api_key = f.api_key;
  }
  if (state.pendingCity) body.weather = state.pendingCity;
  const saveStatus = $('save-status');
  if (!Object.keys(body).length) {
    say(saveStatus, 'info', 'Nothing to save.');
    return;
  }
  if (deletesSavedKey(f) && !confirm('Saving this address deletes the saved key, so it is never sent to another provider. Continue?')) {
    return;
  }
  clearAllFields();
  const btn = $('save');
  busy(btn, true);
  try {
    const data = await api<Settings>('PUT', '/api/settings', body);
    ticket('settings');
    applySettings(data);
    say(saveStatus, '', '');
    snack('Saved');
    await loadStatus();
  } catch (err) {
    if (err instanceof ApiFailure && err.status === 422) {
      say(saveStatus, 'failed', markFields(err.fields) ? 'Check the highlighted fields.' : 'Some fields are not valid.');
    } else {
      say(saveStatus, 'failed', errorText(err));
    }
  } finally {
    busy(btn, false);
  }
}

async function removeKey() {
  const s = state.settings;
  if (!s) return;
  const dirtyNote = isDirty() ? ' Unsaved changes in the form will be lost.' : '';
  if (!confirm('Remove the saved API key? Tha then uses the key from .env, if any.' + dirtyNote)) return;
  const btn = $('remove-key');
  busy(btn, true);
  try {
    const data = await api<Settings>('PUT', '/api/settings', {
      llm: { base_url: s.llm.base_url, model: s.llm.model, api_key: null },
    });
    ticket('settings');
    applySettings(data);
    say($('save-status'), '', '');
    snack('Saved key removed');
    await loadStatus();
  } catch (err) {
    say($('save-status'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

// ---- Boards (own section, outside the settings form) -------------------

function setPairError(text: string) {
  $('err-pair').textContent = text;
  $('err-pair').hidden = !text;
}

async function loadBoards() {
  const current = ticket('boards');
  try {
    const boards = await api<Board[]>('GET', '/api/boards');
    if (!current()) return;
    $('boards-empty').hidden = boards.length > 0;
    $('boards-list').replaceChildren(...boards.map(boardItem));
    say($('boards-message'), '', '');
  } catch (err) {
    if (current()) say($('boards-message'), 'failed', errorText(err));
  }
}

function boardItem(board: Board) {
  const li = make('li', '', 'board');
  const info = make('div');
  const last = board.last_seen ? 'Last connection: ' + formatDate(board.last_seen) : 'Never connected';
  info.append(make('p', board.id, 'board-id'), make('p', last, 'hint'));
  const remove = button('Remove');
  remove.setAttribute('aria-label', 'Remove board ' + board.id);
  remove.addEventListener('click', () => removeBoard(board.id, remove));
  li.append(info, remove);
  return li;
}

async function pairBoard(ev: SubmitEvent) {
  ev.preventDefault();
  const input = $('pair-code');
  const code = input.value.replace(/\s/g, '');
  if (!/^\d{6}$/.test(code)) {
    setPairError('Enter the 6 digits shown on the board.');
    return;
  }
  const btn = $('pair');
  busy(btn, true);
  try {
    await api('POST', '/api/boards', { code });
    input.value = '';
    setPairError('');
    snack('Board paired');
    await loadBoards();
  } catch (err) {
    if (err instanceof ApiFailure && (err.status === 404 || err.status === 422)) {
      setPairError('Code not found or expired. Check the code on the board.');
    } else {
      say($('boards-message'), 'failed', errorText(err));
    }
  } finally {
    busy(btn, false);
  }
}

async function removeBoard(id: string, btn: HTMLButtonElement) {
  if (!confirm('Remove this board? It stops working until you pair it again.')) return;
  busy(btn, true);
  try {
    await api('DELETE', '/api/boards/' + encodeURIComponent(id));
    snack('Board removed');
  } catch (err) {
    if (!(err instanceof ApiFailure && err.status === 404)) {
      busy(btn, false);
      say($('boards-message'), 'failed', errorText(err));
      return;
    }
  }
  await loadBoards();
  $('boards-heading').focus(); // the removed button is gone: keep focus in this section
}

async function testConnection() {
  const btn = $('test-connection');
  const out = $('connection-result');
  const f = readForm();
  const body: { base_url: string; model: string; api_key?: string } = { base_url: normalizeUrl(f.base_url), model: f.model.trim() };
  if (f.api_key) body.api_key = f.api_key;
  busy(btn, true);
  say(out, '', '');
  try {
    const r = await api<ConnectionResult>('POST', '/api/settings/test', body);
    const kind = r.result === 'ok' ? 'ok' : r.result === 'model_not_found' ? 'warning' : 'failed';
    let text = CONNECTION_TEXT[r.result] || 'Unknown result.';
    if (r.key_sent === false && needsKey()) text += ' No key was sent.';
    if (kind === 'ok') snack(text);
    else say(out, kind, text);
  } catch (err) {
    say(out, 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

// ---- Board -------------------------------------------------------------

type Slider = 'volume' | 'brightness';

const BOARD_POLL_MS = 2000;
const SLIDER_HOLD_MS = 4000; // after a change, incoming data does not move that slider
const SLIDERS: Record<Slider, { input: 'board-volume' | 'board-brightness'; out: string }> = {
  volume: { input: 'board-volume', out: 'board-volume-out' },
  brightness: { input: 'board-brightness', out: 'board-brightness-out' },
};
const holds: Record<Slider, { dragging: boolean; at: number }> = {
  volume: { dragging: false, at: 0 },
  brightness: { dragging: false, at: 0 },
};
let boardSelected: string | null = null;
let boardIds = ''; // ids in the select: rebuilt only when they change, so an open select keeps its state
let boardTurnKey = ''; // board and turn last drawn: the exchange is redrawn only when it changes
let boardSending = false;
let boardPollFailed = false;
let boardTimer: number | undefined;

function boardActive() {
  return state.signedIn && !document.hidden && !$('panel-board').hidden;
}

// Drops a request in flight too: its answer would be stale.
function stopBoardPolling() {
  clearTimeout(boardTimer);
  ticket('board');
}

// The next poll is scheduled only after this one ends, so requests never pile up.
async function pollBoard() {
  clearTimeout(boardTimer);
  if (!boardActive()) return;
  const current = ticket('board');
  try {
    const boards = await api<Board[]>('GET', '/api/boards');
    if (!current()) return;
    renderBoardList(boards);
    const board = boards.find((b) => b.id === boardSelected);
    if (board) {
      renderBoard(board);
      const data = await api<History>('GET', '/api/history?device=' + encodeURIComponent(board.id) + '&limit=1');
      if (!current()) return;
      renderExchange(board.id, Array.isArray(data.turns) && data.turns.length > 0 ? data.turns[0] : null);
    }
    if (boardPollFailed) {
      boardPollFailed = false;
      sayChanged($('board-message'), '', '');
    }
  } catch (err) {
    if (current()) {
      boardPollFailed = true;
      sayChanged($('board-message'), 'failed', errorText(err));
    }
  } finally {
    if (current() && boardActive()) boardTimer = window.setTimeout(pollBoard, BOARD_POLL_MS);
  }
}

function renderBoardList(boards: Board[]) {
  const ids = boards.map((b) => b.id).join('\n');
  const sel = $('board-select');
  if (ids !== boardIds) {
    boardIds = ids;
    sel.replaceChildren(
      ...boards.map((b) => {
        const o = make('option', b.id);
        o.value = b.id;
        return o;
      }),
    );
  }
  if (!boards.some((b) => b.id === boardSelected)) boardSelected = boards.length ? boards[0].id : null;
  if (sel.value !== (boardSelected ?? '')) sel.value = boardSelected ?? '';
  $('board-field').hidden = boards.length < 2; // one board: nothing to choose
  $('board-empty').hidden = boards.length > 0;
  $('board-body').hidden = boards.length === 0;
}

function wifiText(rssi: number | null) {
  if (rssi === null) return '—';
  const level = rssi >= -60 ? 'Strong' : rssi >= -75 ? 'Good' : 'Weak';
  return level + ' (' + rssi + ' dBm)';
}

function timerText(live: BoardLive | null) {
  if (!live) return '—';
  if (live.ringing) return 'Ringing';
  if (live.timer === null) return 'None';
  if (live.timer === 0) return 'Time is over';
  const m = Math.floor(live.timer / 60);
  const s = String(live.timer % 60).padStart(2, '0');
  return m + ':' + s + ' left';
}

function sliderHeld(name: Slider) {
  const h = holds[name];
  return h.dragging || Date.now() - h.at < SLIDER_HOLD_MS;
}

function showOutput(name: Slider) {
  $(SLIDERS[name].out).textContent = $(SLIDERS[name].input).value + '%';
}

function renderBoard(board: Board) {
  const live = board.live;
  say($('board-connection'), live ? 'ok' : 'failed', live ? 'Connected' : 'Not connected');
  say($('board-tha'), '', live ? (live.awake ? 'In a conversation' : 'Waiting for "Thavis"') : '—');
  say($('board-battery'), '', live && live.battery !== null ? live.battery + '%' : '—');
  say($('board-wifi'), '', wifiText(live ? live.rssi : null));
  say($('board-firmware'), '', live ? live.firmware || '—' : '—');
  say($('board-timer'), '', timerText(live));

  for (const name of ['volume', 'brightness'] as const) {
    if (live && !sliderHeld(name)) $(SLIDERS[name].input).value = String(live[name]);
    showOutput(name);
  }
  const off = live === null;
  $('board-volume').disabled = off;
  $('board-brightness').disabled = off;
  $('board-wake').disabled = !live || live.awake;
  $('board-sleep').disabled = off;
  $('board-weather').disabled = off;
  $('board-clock').disabled = off;
  $('board-close').disabled = off;
  $('board-stop').disabled = !live || !live.ringing;
  $('board-offline').hidden = !off;
  $('board-text').disabled = off;
  $('board-send').disabled = off || boardSending;
}

function renderExchange(boardId: string, turn: Turn | null) {
  const key = turn ? boardId + ':' + turn.id : '';
  if (key === boardTurnKey) return;
  boardTurnKey = key;
  $('board-exchange').hidden = !turn;
  $('board-turn').replaceChildren(...(turn ? [turnView(turn)] : []));
}

// The board that was selected when the call started: an error for another board is not shown.
async function sendCommand(cmd: Command) {
  const id = boardSelected;
  if (!id) return;
  try {
    await api('POST', '/api/boards/' + encodeURIComponent(id) + '/command', cmd);
    sayChanged($('board-message'), '', '');
  } catch (err) {
    if (id === boardSelected) sayChanged($('board-message'), 'failed', errorText(err));
  }
}

async function sendMessage(ev: SubmitEvent) {
  ev.preventDefault();
  const input = $('board-text');
  const text = input.value.trim();
  const id = boardSelected;
  if (!text || !id) return;
  const btn = $('board-send');
  boardSending = true;
  busy(btn, true);
  say($('board-send-error'), '', '');
  input.value = ''; // before the request: what is typed meanwhile belongs to the next message
  input.focus();
  try {
    await api('POST', '/api/boards/' + encodeURIComponent(id) + '/message', { text });
  } catch (err) {
    if (!input.value) input.value = text;
    if (id === boardSelected) say($('board-send-error'), 'failed', errorText(err));
  } finally {
    boardSending = false;
    busy(btn, false);
  }
}

// ---- History -----------------------------------------------------------

function formatJson(value: string | null) {
  if (typeof value === 'string') return value;
  return JSON.stringify(value, null, 2) ?? '';
}

function turnView(t: Turn) {
  const art = make('article', '', 'turn');
  const tools = Array.isArray(t.tools) ? t.tools : [];
  const details = make('details');
  details.append(make('summary', 'Tools used (' + tools.length + ')'));
  if (tools.length === 0) details.append(make('p', 'No tools were used.', 'hint'));
  for (const tool of tools) {
    const box = make('div', '', 'tool');
    box.append(
      make('strong', String(tool.name ?? '')),
      make('p', 'Arguments', 'hint'),
      make('pre', formatJson(tool.arguments)),
      make('p', 'Result', 'hint'),
      make('pre', formatJson(tool.result)),
    );
    details.append(box);
  }
  const answer = make('p', t.answer || '(no answer)', 'answer');
  const label = t.source ? SOURCE_LABELS[t.source] : undefined;
  if (label) answer.append(make('span', label, 'source source-' + t.source));
  art.append(
    make('p', formatDate(t.created_at), 'hint'),
    make('p', t.question ?? '', 'question'),
    answer,
    details,
  );
  return art;
}

async function loadTurns(current: () => boolean, before: number | null) {
  const device = $('device').value;
  const more = $('history-more');
  const msg = $('history-message');
  const list = $('history-list');
  if (!before) list.replaceChildren();
  if (!device) {
    state.nextBefore = null;
    more.hidden = true;
    $('history-empty').hidden = false;
    say(msg, '', '');
    return;
  }
  busy(more, true);
  say(msg, 'info', 'Loading...');
  try {
    const path = '/api/history?device=' + encodeURIComponent(device) + '&limit=50' +
      (before ? '&before=' + encodeURIComponent(before) : '');
    const data = await api<History>('GET', path);
    if (!current()) return;
    for (const t of Array.isArray(data.turns) ? data.turns : []) list.append(turnView(t));
    state.nextBefore = data.next_before ?? null;
    more.hidden = state.nextBefore === null;
    $('history-empty').hidden = list.children.length > 0;
    say(msg, '', '');
  } catch (err) {
    if (current()) say(msg, 'failed', errorText(err));
  } finally {
    busy(more, false);
  }
}

async function loadHistory() {
  const current = ticket('history');
  say($('history-message'), 'info', 'Loading...');
  try {
    const devices = await api<Device[]>('GET', '/api/devices');
    if (!current()) return;
    const sel = $('device');
    const prev = sel.value;
    const list = Array.isArray(devices) ? devices : [];
    sel.replaceChildren(
      ...list.map((d) => {
        const o = make('option', String(d.id) + (d.last_seen ? ' · last seen ' + formatDate(d.last_seen) : ''));
        o.value = String(d.id);
        return o;
      }),
    );
    if (list.some((d) => String(d.id) === prev)) sel.value = prev;
    $('device-field').hidden = list.length < 2; // one device: nothing to choose
    await loadTurns(current, null);
  } catch (err) {
    if (current()) say($('history-message'), 'failed', errorText(err));
  }
}

// ---- Usage -------------------------------------------------------------

function fmtInt(n: number) {
  return Number(n || 0).toLocaleString('en-GB');
}

function costText(row: UsageRow) {
  if (row.cost_usd == null) return 'unknown';
  const v = Number(row.cost_usd);
  return '$' + (v < 1 ? v.toFixed(4) : v.toFixed(2)) + (row.cost_partial ? ' + unknown' : '');
}

function usageRow(label: string, row: UsageRow) {
  const tr = document.createElement('tr');
  const head = make('th', label);
  head.scope = 'row';
  tr.append(
    head,
    make('td', fmtInt(row.requests)),
    make('td', fmtInt(row.prompt_tokens)),
    make('td', fmtInt(row.completion_tokens)),
    make('td', costText(row)),
  );
  return tr;
}

function renderUsage(u: Usage) {
  $('usage-totals-body').replaceChildren(usageRow('Today', u.today || {}), usageRow('Last 30 days', u.last_30_days || {}));
  const days = (Array.isArray(u.days) ? u.days : []).filter((d) => d.requests > 0);
  $('usage-days-body').replaceChildren(...days.map((d) => usageRow(String(d.date), d)));
  $('usage-days-wrap').hidden = days.length === 0;
  $('usage-empty').hidden = days.length > 0;
  const left = $('usage-remaining');
  left.hidden = u.remaining_requests == null;
  if (!left.hidden) left.textContent = 'Requests left today: ' + u.remaining_requests;
}

async function loadUsage() {
  const current = ticket('usage');
  say($('usage-message'), 'info', 'Loading...');
  try {
    const u = await api<Usage>('GET', '/api/usage');
    if (!current()) return;
    renderUsage(u);
    say($('usage-message'), '', '');
  } catch (err) {
    if (current()) say($('usage-message'), 'failed', errorText(err));
  }
}

// ---- Wiring ------------------------------------------------------------

$('login-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const input = $('login-password');
  const btn = $('login-submit');
  busy(btn, true);
  say($('login-error'), '', '');
  try {
    await api('POST', '/api/login', { password: input.value });
    input.value = '';
    state.signedIn = true;
    await boot();
  } catch (err) {
    say($('login-error'), 'failed', errorText(err));
    input.focus();
  } finally {
    busy(btn, false);
  }
});

$('sign-out').addEventListener('click', async () => {
  const btn = $('sign-out');
  busy(btn, true);
  try {
    await api('POST', '/api/logout');
    location.reload(); // drops the history and settings still in the page
  } catch (err) {
    say($('app-message'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
});

$('boot-retry').addEventListener('click', boot);

function tabOf(ev: Event): Tab | null {
  const tab = ev.target instanceof Element ? ev.target.closest('[role="tab"]') : null;
  const name = tab ? tab.id.slice('tab-'.length) : '';
  return isTab(name) ? name : null;
}

const tablist = $('tablist');
tablist.addEventListener('click', (ev) => {
  const tab = tabOf(ev);
  if (tab) openTab(tab, { push: true });
});
tablist.addEventListener('keydown', (ev) => {
  const tab = tabOf(ev);
  if (!tab) return;
  const cur = TABS.indexOf(tab);
  let next: number;
  if (ev.key === 'ArrowRight') next = (cur + 1) % TABS.length;
  else if (ev.key === 'ArrowLeft') next = (cur + TABS.length - 1) % TABS.length;
  else if (ev.key === 'Home') next = 0;
  else if (ev.key === 'End') next = TABS.length - 1;
  else return;
  ev.preventDefault();
  openTab(TABS[next], { push: true, focus: true });
});

window.addEventListener('hashchange', () => {
  if (!$('app-view').hidden) openTab(tabFromHash(), { push: false });
});

$('status-refresh').addEventListener('click', () => loadStatus());

const settingsForm = $('settings-form');
settingsForm.addEventListener('submit', saveSettings);
for (const type of ['input', 'change']) {
  settingsForm.addEventListener(type, (ev) => {
    if (ev.target instanceof Element && ev.target.id) clearField(ev.target.id);
    say($('save-status'), '', ''); // it described the form before this edit
    refreshSettings();
  });
}
$('provider').addEventListener('change', () => {
  const preset = presetById($('provider').value);
  if (preset) {
    $('base-url').value = preset.base_url;
    clearField('base-url');
    clearField('model');
    state.models = [];
    renderModels((preset.models && preset.models[0]) || '');
    loadModels();
  }
});
$('base-url').addEventListener('change', () => {
  state.models = [];
  renderModels($('model').value);
  loadModels();
});
$('api-key').addEventListener('change', () => loadModels({ typedKey: true }));
for (const icon of document.querySelectorAll<HTMLButtonElement>('.info')) {
  icon.addEventListener('click', () => icon.focus()); // Safari does not focus a clicked button
  icon.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') icon.blur();
  });
}
$('refresh-models').addEventListener('click', () => loadModels({ typedKey: true, announce: true }));
$('model').addEventListener('change', () => {
  const other = $('model').value === OTHER;
  $('model-custom-field').hidden = !other;
  if (other) $('model-custom').focus();
});
$('model-custom').addEventListener('input', () => clearField('model'));
$('base-url').addEventListener('input', () => {
  $('provider').value = providerFor($('base-url').value);
});
$('remove-key').addEventListener('click', removeKey);
$('city-search').addEventListener('click', searchCities);
$('city-query').addEventListener('input', () => {
  ticket('cities'); // drops the answer to a search for the previous text
  state.pendingCity = null;
  $('city-results').replaceChildren();
  say($('city-message'), '', '');
});
$('city-query').addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter') {
    ev.preventDefault();
    searchCities();
  }
});
$('test-connection').addEventListener('click', testConnection);

$('device').addEventListener('change', () => {
  state.nextBefore = null;
  loadTurns(ticket('history'), null);
});
$('history-more').addEventListener('click', () => {
  loadTurns(isCurrent('history', seqs.history || 0), state.nextBefore);
});

$('pair-form').addEventListener('submit', pairBoard);
$('pair-code').addEventListener('input', () => setPairError(''));

$('board-open-settings').addEventListener('click', () => openTab('settings', { push: true }));
$('board-select').addEventListener('change', () => {
  boardSelected = $('board-select').value;
  holds.volume.at = 0; // the slider held for the previous board is not held for this one
  holds.brightness.at = 0;
  pollBoard();
});
for (const name of ['volume', 'brightness'] as const) {
  const input = $(SLIDERS[name].input);
  input.addEventListener('pointerdown', () => {
    holds[name].dragging = true;
  });
  input.addEventListener('input', () => {
    holds[name].at = Date.now();
    showOutput(name);
  });
  input.addEventListener('change', () => {
    holds[name].at = Date.now();
    const value = Number(input.value);
    sendCommand(name === 'volume' ? { volume: value } : { brightness: value });
  });
}
const releaseSliders = () => {
  holds.volume.dragging = false;
  holds.brightness.dragging = false;
};
window.addEventListener('pointerup', releaseSliders);
window.addEventListener('pointercancel', releaseSliders);
$('board-wake').addEventListener('click', () => sendCommand({ wake: true }));
$('board-sleep').addEventListener('click', () => sendCommand({ sleep: true }));
$('board-stop').addEventListener('click', () => sendCommand({ stop_ringing: true }));
$('board-weather').addEventListener('click', () => sendCommand({ dashboard: 'meteo' }));
$('board-clock').addEventListener('click', () => sendCommand({ dashboard: 'orologio' }));
$('board-close').addEventListener('click', () => sendCommand({ dashboard: 'none' }));
$('board-form').addEventListener('submit', sendMessage);
// Back to the tab, or back to the page after it was hidden: polling restarts; hidden: it stops.
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopBoardPolling();
  else pollBoard();
});

boot();
