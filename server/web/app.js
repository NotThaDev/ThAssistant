// ThAssistant configuration page. Plain ES module: no framework, no build.
// Server data is untrusted: only createElement, textContent and replaceChildren are used.

const TABS = ['status', 'settings', 'history', 'usage'];
const ICONS = { ok: '✓', warning: '⚠', failed: '✕', info: 'i' };
const MESSAGES = {
  wrong_password: 'Wrong password',
  too_many_attempts: 'Too many attempts, try again in a minute',
  login_disabled: 'Sign-in is disabled. Set ADMIN_PASSWORD in server/.env and restart the server.',
  bad_secret_key: 'SECRET_KEY is missing or not valid. Set it in server/.env (see .env.example) and restart the server.',
  db_unavailable: 'The database is not reachable.',
  city_search_unavailable: 'City search is not available right now.',
  test_running: 'A test is already running.',
  invalid_input: 'Some fields are not valid.',
};
const CONNECTION_TEXT = {
  ok: 'Connection works',
  key_rejected: 'The provider rejected the key',
  unreachable: 'Cannot reach the provider at this address',
  model_not_found: "Connected, but this model is not in the provider's list",
};
const CHECK_NAMES = { db: 'Database', llm: 'LLM', weather: 'Weather', voice: 'Voice' };
const CHECK_DETAILS = {
  missing_key: 'No API key is set.',
  rejected_key: 'The provider rejected the key.',
  rate_limited: 'The provider is rate limiting requests.',
  unreachable: 'Cannot reach the provider.',
  generic_error: 'The provider returned an error.',
  db_unavailable: 'The database is not reachable.',
  tool_not_called: 'The model answered without calling the test tool.',
  weather_unavailable: 'The weather service is not available.',
  empty_audio: 'The voice produced no audio.',
  timeout: 'Timed out.',
};
const CHECK_STATUS = { ok: ['ok', 'OK'], warning: ['warning', 'Warning'], failed: ['failed', 'Failed'] };
const KEY_TEXT = {
  db: ['ok', 'Saved on this page'],
  env: ['ok', 'From .env'],
  not_needed: ['info', 'Not needed'],
  none: ['failed', 'Missing'],
  unreadable: ['failed', 'Unreadable'],
};
// Form field -> input id, error id, and the text shown for a 422 on that field.
const FIELDS = {
  language: { input: 'language', err: 'err-language', text: 'Choose English or Italian.' },
  'llm.base_url': { input: 'base-url', err: 'err-base-url', text: 'Enter an http or https address, without user name, query or fragment.' },
  'llm.model': { input: 'model', err: 'err-model', text: 'Enter a model name of 1 to 200 characters.' },
  'llm.api_key': { input: 'api-key', err: 'err-api-key', text: 'Keys are printable ASCII without spaces, up to 500 characters.' },
  weather: { input: 'city-query', err: 'err-weather', text: 'Pick a city from the search results.' },
  'weather.city': { input: null, err: 'err-weather', text: 'Pick a city from the search results.' },
};

const OTHER = '__other__'; // select value for "Other…": the name is typed by hand

const state = {
  signedIn: false,
  status: null,
  settings: null,
  presets: [],
  baseline: null,
  models: [], // listed by the provider in the form
  pendingCity: null,
  nextBefore: null,
  fullRunning: false,
};
const seqs = {};

const $ = (id) => document.getElementById(id);

function make(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, className = 'secondary') {
  const b = make('button', label, className);
  b.type = 'button';
  return b;
}

function busy(btn, on) {
  if (btn) btn.disabled = on;
}

// Shows a message with an icon and text. An empty kind clears the element.
function say(el, kind, text) {
  el.dataset.kind = kind || '';
  if (!kind) {
    el.textContent = text;
    return;
  }
  const icon = make('span', ICONS[kind], 'icon');
  icon.setAttribute('aria-hidden', 'true');
  el.replaceChildren(icon, document.createTextNode(' ' + text));
}

// Each call starts a new request for `key`; older responses check it and stop.
function ticket(key) {
  seqs[key] = (seqs[key] || 0) + 1;
  return isCurrent(key, seqs[key]);
}

function isCurrent(key, n) {
  return () => seqs[key] === n;
}

function normalizeUrl(url) {
  return String(url || '').trim().replace(/\/+$/, '');
}

function formatDate(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value ?? '') : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

function errorText(err) {
  if (err.status === 0) return 'Cannot reach the server.';
  return MESSAGES[err.code] || 'Request failed (' + err.status + ').';
}

async function api(method, path, body) {
  const init = { method, credentials: 'same-origin', headers: {} };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch (_) {
    throw { status: 0, code: 'network', fields: [] };
  }
  if (res.status === 401 && path !== '/api/login') expireSession();
  if (res.ok) {
    if (res.status === 204) return null;
    try {
      return await res.json();
    } catch (_) {
      throw { status: res.status, code: 'bad_response', fields: [] };
    }
  }
  let data = null;
  try {
    data = await res.json();
  } catch (_) {
    // Not JSON: keep the generic code.
  }
  const code = data && typeof data.error === 'string' ? data.error : 'http_' + res.status;
  const fields = data && Array.isArray(data.fields) ? data.fields.filter((f) => typeof f === 'string') : [];
  throw { status: res.status, code, fields };
}

function expireSession() {
  if (!state.signedIn) return;
  showLogin('Session expired. Sign in again.');
}

function showView(name) {
  for (const v of ['boot', 'login', 'app']) $(v + '-view').hidden = v !== name;
}

function showLogin(notice) {
  state.signedIn = false;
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
    state.status = await api('GET', '/api/status');
    state.signedIn = true;
    showView('app');
    renderBanners();
    openTab(tabFromHash(), { push: false });
  } catch (err) {
    if (err.status === 401) {
      showLogin('');
      return;
    }
    say($('boot-message'), 'failed', errorText(err));
    $('boot-retry').hidden = false;
  }
}

// ---- Tabs -------------------------------------------------------------

function tabFromHash() {
  const name = location.hash.slice(1);
  return TABS.includes(name) ? name : 'status';
}

function openTab(name, { push = true, focus = false } = {}) {
  if (!TABS.includes(name)) name = 'status';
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
  loaders[name]();
}

const loaders = {
  status: () => loadStatus(),
  // Keep unsaved form edits: the form is not refilled while it is dirty.
  settings: () => (isDirty() ? undefined : loadSettings()),
  history: () => loadHistory(),
  usage: () => loadUsage(),
};

// ---- Status and banners ----------------------------------------------

async function loadStatus() {
  const current = ticket('status');
  const btn = $('status-refresh');
  busy(btn, true);
  try {
    const status = await api('GET', '/api/status');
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
  const [kind, text] = KEY_TEXT[s.key_source] || ['info', 'Unknown'];
  say($('st-key'), kind, text);
  if (s.last_answer_at) say($('st-last'), 'info', formatDate(s.last_answer_at));
  else say($('st-last'), 'info', s.db === 'ok' ? 'No answers yet' : 'Unknown');
}

function renderBanners() {
  const s = state.status;
  const items = [];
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
    normalizeUrl(f.base_url) !== normalizeUrl(state.baseline.base_url) ||
    f.model.trim() !== state.baseline.model.trim() ||
    f.api_key !== '' ||
    state.pendingCity !== null ||
    cityTyped()
  );
}

// True when the city field holds text that is neither the saved city nor a chosen result.
function cityTyped() {
  const known = state.pendingCity ? state.pendingCity.city : state.baseline.city;
  return $('city-query').value.trim() !== known;
}

function presetById(id) {
  return state.presets.find((p) => p.id === id) || null;
}

function providerFor(url) {
  const u = normalizeUrl(url);
  const hit = state.presets.find((p) => normalizeUrl(p.base_url) === u);
  return hit ? hit.id : 'custom';
}

function getModel() {
  return $('model').value === OTHER ? $('model-custom').value.trim() : $('model').value;
}

// The chosen model is always an option, so loading a list never changes the choice.
function renderModels(chosen) {
  const select = $('model');
  const option = (value, text = value) => {
    const o = make('option', text);
    o.value = value;
    return o;
  };
  const group = (label, models) => {
    const g = make('optgroup');
    g.label = label;
    g.append(...models.map((m) => option(m)));
    return g;
  };
  const preset = presetById($('provider').value);
  const recommended = (preset && preset.models) || [];
  const others = state.models.filter((m) => !recommended.includes(m));
  const nodes = [];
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
async function loadModels({ typedKey = false } = {}) {
  const current = ticket('models');
  const btn = $('refresh-models');
  const out = $('model-status');
  const f = readForm();
  const body = { base_url: normalizeUrl(f.base_url) };
  if (typedKey && f.api_key) body.api_key = f.api_key;
  if (!body.base_url) {
    say(out, '', '');
    busy(btn, false);
    return;
  }
  busy(btn, true);
  say(out, 'info', 'Loading models…');
  try {
    const r = await api('POST', '/api/models', body);
    if (!current()) return;
    state.models = Array.isArray(r.models) ? r.models.filter((m) => typeof m === 'string') : [];
    renderModels($('model').value);
    if (r.result === 'ok' && state.models.length) say(out, 'ok', state.models.length + ' models from the provider');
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

function keyText(source, last4) {
  if (source === 'db') return ['ok', last4 ? 'Saved key ending in ' + last4 : 'Saved key'];
  if (source === 'env') return ['ok', 'Using the key from .env'];
  if (source === 'unreadable') {
    return ['failed', 'The saved key cannot be read, because SECRET_KEY changed. Enter the key again.'];
  }
  if (source === 'not_needed') return ['info', 'Not needed for this provider'];
  return ['warning', 'No API key saved'];
}

// True when saving this form would delete the stored key (URL changed, no new key typed).
function deletesSavedKey(f) {
  const s = state.settings;
  if (!s) return false;
  const source = s.llm.key ? s.llm.key.source : 'none';
  return (
    !f.api_key &&
    (source === 'db' || source === 'unreadable') &&
    normalizeUrl(f.base_url) !== normalizeUrl(s.llm.base_url)
  );
}

function applySettings(data) {
  state.settings = data;
  state.presets = Array.isArray(data.presets) ? data.presets : [];
  state.pendingCity = null;
  const baseUrl = data.llm.base_url || '';
  buildProviders();
  $('language').value = data.language;
  $('base-url').value = baseUrl;
  state.models = [];
  $('api-key').value = '';
  state.baseline = { language: data.language, base_url: baseUrl, model: data.llm.model || '', city: data.weather.city };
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
    const key = s.llm.key || {};
    const needsKey = !(preset && preset.needs_key === false);
    const hasKey = key.source === 'db' || key.source === 'env';
    const otherUrl = normalizeUrl(f.base_url) !== normalizeUrl(s.llm.base_url);
    let [kind, text] = keyText(key.source, key.last4);
    if (!needsKey) [kind, text] = ['info', 'Not needed for this provider'];
    else if (hasKey && otherUrl) [kind, text] = ['info', 'Enter the key for this provider'];
    say($('key-status'), kind, text);
    // Dots stand for a key that is in use; the key itself never reaches the page.
    $('api-key').placeholder = needsKey && hasKey && !otherUrl ? '••••••••••••' : '';
    $('remove-key').hidden = !(key.source === 'db' || key.source === 'unreadable');
    const warn = deletesSavedKey(f);
    $('url-warning').hidden = !warn;
    say($('url-warning'), warn ? 'warning' : '', warn ? 'Saving this address deletes the saved key, so it is never sent to another provider.' : '');
  }
  updateFullTest();
}

function updateFullTest() {
  const dirty = isDirty();
  $('full-test').disabled = state.fullRunning || dirty;
  $('full-test-note').hidden = !dirty;
}

function needsKey() {
  const preset = presetById($('provider').value);
  return !(preset && preset.needs_key === false);
}

async function loadSettings() {
  const current = ticket('settings');
  try {
    const data = await api('GET', '/api/settings');
    if (!current()) return;
    applySettings(data);
    say($('save-status'), '', '');
  } catch (err) {
    if (current()) say($('save-status'), 'failed', errorText(err));
  }
}

// Field errors from a 422: only field names come from the server, never the values.
function clearField(id) {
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

function markFields(fields) {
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

function chooseCity(c, label, btn) {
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

function renderCities(list) {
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
    const list = await api('GET', '/api/cities?q=' + encodeURIComponent(q));
    if (!current()) return;
    const count = renderCities(Array.isArray(list) ? list : []);
    say($('city-message'), count ? 'info' : 'warning', count ? 'Choose a city.' : 'No city found.');
  } catch (err) {
    if (current()) say($('city-message'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

async function saveSettings(ev) {
  ev.preventDefault();
  if (!state.baseline) {
    loadSettings(); // the first load failed: retry instead of saving an unknown form
    return;
  }
  if (cityTyped()) {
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
  const body = {};
  if (f.language !== state.baseline.language) body.language = f.language;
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
    const data = await api('PUT', '/api/settings', body);
    ticket('settings');
    applySettings(data);
    say(saveStatus, 'ok', 'Saved');
    await loadStatus();
  } catch (err) {
    if (err.status === 422) {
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
  const dirtyNote = isDirty() ? ' Unsaved changes in the form will be lost.' : '';
  if (!confirm('Remove the saved API key? Tha then uses the key from .env, if any.' + dirtyNote)) return;
  const btn = $('remove-key');
  busy(btn, true);
  try {
    const data = await api('PUT', '/api/settings', {
      llm: { base_url: s.llm.base_url, model: s.llm.model, api_key: null },
    });
    ticket('settings');
    applySettings(data);
    say($('save-status'), 'ok', 'Saved key removed.');
    await loadStatus();
  } catch (err) {
    say($('save-status'), 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

async function testConnection() {
  const btn = $('test-connection');
  const out = $('connection-result');
  const f = readForm();
  const body = { base_url: normalizeUrl(f.base_url), model: f.model.trim() };
  if (f.api_key) body.api_key = f.api_key;
  busy(btn, true);
  say(out, '', '');
  try {
    const r = await api('POST', '/api/settings/test', body);
    const kind = r.result === 'ok' ? 'ok' : r.result === 'model_not_found' ? 'warning' : 'failed';
    let text = CONNECTION_TEXT[r.result] || 'Unknown result.';
    if (r.key_sent === false && needsKey()) text += ' No key was sent.';
    say(out, kind, text);
  } catch (err) {
    say(out, 'failed', errorText(err));
  } finally {
    busy(btn, false);
  }
}

function checkRow(c) {
  const li = make('li');
  const [kind, label] = CHECK_STATUS[c.status] || ['info', String(c.status)];
  const reason = c.detail ? CHECK_DETAILS[c.detail] || String(c.detail) : '';
  const seconds = Number.isFinite(c.ms) ? (c.ms / 1000).toFixed(1) + ' s' : '';
  const stat = make('span');
  say(stat, kind, label);
  li.append(make('strong', CHECK_NAMES[c.id] || String(c.id)), stat, make('p', [reason, seconds].filter(Boolean).join(' · '), 'hint'));
  return li;
}

async function runFullTest() {
  const btn = $('full-test');
  const list = $('full-test-results');
  const message = $('full-test-message');
  state.fullRunning = true;
  updateFullTest();
  list.replaceChildren();
  say(message, '', '');
  try {
    const r = await api('POST', '/api/test');
    const checks = Array.isArray(r.checks) ? r.checks : [];
    list.replaceChildren(...checks.map(checkRow));
  } catch (err) {
    say(message, 'failed', errorText(err));
  } finally {
    state.fullRunning = false;
    updateFullTest();
    busy(btn, false);
  }
}

// ---- History -----------------------------------------------------------

function formatJson(value) {
  if (typeof value === 'string') return value;
  return JSON.stringify(value, null, 2) ?? '';
}

function turnView(t) {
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
  art.append(
    make('p', formatDate(t.created_at), 'hint'),
    make('p', t.question ?? '', 'question'),
    make('p', t.answer || '(no answer)', 'answer'),
    details,
  );
  return art;
}

async function loadTurns(current, before) {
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
    const data = await api('GET', path);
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
    const devices = await api('GET', '/api/devices');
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

function fmtInt(n) {
  return Number(n || 0).toLocaleString('en-GB');
}

function costText(row) {
  if (row.cost_usd == null) return 'unknown';
  const v = Number(row.cost_usd);
  return '$' + (v < 1 ? v.toFixed(4) : v.toFixed(2)) + (row.cost_partial ? ' + unknown' : '');
}

function usageRow(label, row) {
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

function renderUsage(u) {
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
    const u = await api('GET', '/api/usage');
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

const tablist = $('tablist');
tablist.addEventListener('click', (ev) => {
  const tab = ev.target.closest('[role="tab"]');
  if (tab) openTab(tab.id.slice('tab-'.length), { push: true });
});
tablist.addEventListener('keydown', (ev) => {
  const tab = ev.target.closest('[role="tab"]');
  if (!tab) return;
  const cur = TABS.indexOf(tab.id.slice('tab-'.length));
  let next;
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
    if (ev.target.id) clearField(ev.target.id);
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
$('refresh-models').addEventListener('click', () => loadModels({ typedKey: true }));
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
$('full-test').addEventListener('click', runFullTest);

$('device').addEventListener('change', () => {
  state.nextBefore = null;
  loadTurns(ticket('history'), null);
});
$('history-more').addEventListener('click', () => {
  loadTurns(isCurrent('history', seqs.history || 0), state.nextBefore);
});

boot();
