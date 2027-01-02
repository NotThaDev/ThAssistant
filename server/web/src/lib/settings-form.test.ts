import test from 'node:test';
import assert from 'node:assert/strict';
import {
  OTHER,
  buildUpdate,
  cityTyped,
  deletesSavedKey,
  isDirty,
  keyText,
  modelGroups,
  normalizeUrl,
  providerFor,
  FIELD_ERRORS,
  CONNECTION_TEXT,
  type Form,
} from './settings-form.ts';
import type { Preset, Settings } from './settings.ts';

const saved: Settings = {
  language: 'en',
  spoken_language: 'any',
  llm: { base_url: 'https://api.example.com/v1', model: 'm1', key: { source: 'db', last4: 'abcd' } },
  weather: { city: 'Rome', lat: 41.9, lon: 12.5 },
  presets: [],
};

const base: Form = { language: 'en', spoken_language: 'any', base_url: 'https://api.example.com/v1', model: 'm1', api_key: '', city: 'Rome' };
const form = (over: Partial<Form> = {}): Form => ({ ...base, ...over });

const presets: Preset[] = [
  { id: 'openai', name: 'OpenAI', base_url: 'https://api.openai.com/v1', models: ['gpt-a'], needs_key: true, tested: true },
];

test('normalizeUrl trims spaces and trailing slashes', () => {
  assert.equal(normalizeUrl(' https://a.test/v1/// '), 'https://a.test/v1');
});

test('providerFor finds the preset by URL, ignoring a trailing slash', () => {
  assert.equal(providerFor('https://api.openai.com/v1/', presets), 'openai');
  assert.equal(providerFor('https://other.test/v1', presets), 'custom');
});

test('cityTyped compares with the picked city, or the saved one when none is picked', () => {
  assert.equal(cityTyped(form(), saved, null), false);
  assert.equal(cityTyped(form({ city: ' Rome ' }), saved, null), false);
  assert.equal(cityTyped(form({ city: 'Milan' }), saved, null), true);
  assert.equal(cityTyped(form({ city: 'Milan' }), saved, { city: 'Milan', lat: 1, lon: 2 }), false);
  assert.equal(cityTyped(form({ city: 'Rome' }), saved, { city: 'Milan', lat: 1, lon: 2 }), true);
});

test('isDirty is false for an unchanged form, also with a trailing slash or spaces-only key', () => {
  assert.equal(isDirty(form(), saved, null), false);
  assert.equal(isDirty(form({ base_url: 'https://api.example.com/v1/' }), saved, null), false);
  assert.equal(isDirty(form({ api_key: '   ' }), saved, null), false);
});

test('isDirty is true for a language, a typed key, a picked city or a typed city', () => {
  assert.equal(isDirty(form({ language: 'it' }), saved, null), true);
  assert.equal(isDirty(form({ api_key: 'sk-1' }), saved, null), true);
  assert.equal(isDirty(base, saved, { city: 'Rome', lat: 41.9, lon: 12.5 }), true);
  assert.equal(isDirty(form({ city: 'Milan' }), saved, null), true);
});

test('deletesSavedKey is true only for a saved key that cannot follow a new address', () => {
  const moved = form({ base_url: 'https://other.test/v1' });
  assert.equal(deletesSavedKey(moved, saved), true);
  const unreadable: Settings = { ...saved, llm: { ...saved.llm, key: { source: 'unreadable', last4: null } } };
  assert.equal(deletesSavedKey(moved, unreadable), true);
  const env: Settings = { ...saved, llm: { ...saved.llm, key: { source: 'env', last4: null } } };
  assert.equal(deletesSavedKey(moved, env), false);
  assert.equal(deletesSavedKey({ ...moved, api_key: 'sk-1' }, saved), false);
  assert.equal(deletesSavedKey(form(), saved), false);
});

test('buildUpdate returns an empty body when nothing changed', () => {
  assert.deepEqual(buildUpdate(form(), saved, null), {});
});

test('buildUpdate sends only the language that changed', () => {
  assert.deepEqual(buildUpdate(form({ language: 'it' }), saved, null), { language: 'it' });
});

test('the spoken language is a change of its own', () => {
  const edited = form({ spoken_language: 'italian' });
  assert.equal(isDirty(edited, saved, null), true);
  assert.deepEqual(buildUpdate(edited, saved, null), { spoken_language: 'italian' });
});

test('buildUpdate sends base_url, model and api_key when a new key is typed', () => {
  assert.deepEqual(buildUpdate(form({ api_key: ' sk-1 ' }), saved, null), {
    llm: { base_url: 'https://api.example.com/v1', model: 'm1', api_key: 'sk-1' },
  });
});

test('buildUpdate sends no api_key when the URL changed without a key', () => {
  const body = buildUpdate(form({ base_url: 'https://other.test/v1/' }), saved, null);
  assert.deepEqual(body, { llm: { base_url: 'https://other.test/v1', model: 'm1' } });
  assert.equal('api_key' in (body.llm ?? {}), false);
});

test('buildUpdate sends the picked city as weather', () => {
  const picked = { city: 'Milan', lat: 45.5, lon: 9.2 };
  assert.deepEqual(buildUpdate(form({ city: 'Milan' }), saved, picked), { weather: picked });
});

test('keyText gives the text and kind for each key source', () => {
  assert.deepEqual(keyText('db', 'abcd'), ['', 'Saved key ending in abcd']);
  assert.deepEqual(keyText('db', null), ['', 'Saved key']);
  assert.deepEqual(keyText('env', null), ['', 'Using the key from .env']);
  assert.deepEqual(keyText('unreadable', null)[0], 'failed');
  assert.deepEqual(keyText('not_needed', null), ['info', 'Not needed for this provider']);
  assert.deepEqual(keyText('none', null), ['warning', 'No API key saved']);
});

test('modelGroups puts the chosen model in extra only when neither group has it', () => {
  const rec = ['a', 'b'];
  assert.deepEqual(modelGroups('a', rec, ['a', 'c']), { extra: null, recommended: rec, others: ['c'] });
  assert.deepEqual(modelGroups('c', rec, ['a', 'c']), { extra: null, recommended: rec, others: ['c'] });
  assert.deepEqual(modelGroups('x', rec, ['a', 'c']), { extra: 'x', recommended: rec, others: ['c'] });
  assert.deepEqual(modelGroups('', rec, []), { extra: null, recommended: rec, others: [] });
  assert.deepEqual(modelGroups(OTHER, rec, ['c']), { extra: null, recommended: rec, others: ['c'] });
});

test('FIELD_ERRORS and CONNECTION_TEXT keep their texts', () => {
  assert.equal(FIELD_ERRORS['llm.model'], 'Enter a model name of 1 to 200 characters.');
  assert.equal(CONNECTION_TEXT.model_not_found, "Connected, but this model is not in the provider's list");
});
