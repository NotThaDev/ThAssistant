import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiFailure, api, errorText, onSessionExpired } from './api.ts';
import { choosePassword, setupNeeded, signIn, signOut } from './auth.ts';
import { getStatus } from './status.ts';
import { getBoards, pairBoard, removeBoard, sendCommand, sendMessage } from './boards.ts';
import { getSettings, saveSettings, testConnection, listModels, searchCities } from './settings.ts';
import { getDevices, getHistory } from './history.ts';
import { getUsage } from './usage.ts';

type Call = { url: string; method: string; body: unknown };
const calls: Call[] = [];
let reply: () => Response = () => new Response('{}', { status: 200 });

globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
  calls.push({ url: String(url), method: init?.method ?? '', body: init?.body ? JSON.parse(String(init.body)) : undefined });
  return reply();
}) as typeof fetch;

const cases: [string, () => Promise<unknown>, string, string][] = [
  ['/login', () => signIn('pw'), 'POST', '/api/login'],
  ['/logout', () => signOut(), 'POST', '/api/logout'],
  ['/setup', () => setupNeeded(), 'GET', '/api/setup'],
  ['/setup (choose)', () => choosePassword('pw'), 'POST', '/api/setup'],
  ['/status', () => getStatus(), 'GET', '/api/status'],
  ['/boards', () => getBoards(), 'GET', '/api/boards'],
  ['/boards (pair)', () => pairBoard('123456'), 'POST', '/api/boards'],
  ['/boards/{id}', () => removeBoard('a/b'), 'DELETE', '/api/boards/a%2Fb'],
  ['/boards/{id}/command', () => sendCommand('a', { wake: true }), 'POST', '/api/boards/a/command'],
  ['/boards/{id}/message', () => sendMessage('a', 'hi'), 'POST', '/api/boards/a/message'],
  ['/settings', () => getSettings(), 'GET', '/api/settings'],
  ['/settings (save)', () => saveSettings({ language: 'it' }), 'PUT', '/api/settings'],
  ['/settings/test', () => testConnection({ base_url: 'https://x.test', model: 'm' }), 'POST', '/api/settings/test'],
  ['/models', () => listModels({ base_url: 'https://x.test' }), 'POST', '/api/models'],
  ['/cities', () => searchCities('Ro ma'), 'GET', '/api/cities?q=Ro%20ma'],
  ['/devices', () => getDevices(), 'GET', '/api/devices'],
  ['/history', () => getHistory('dev', 50, 7), 'GET', '/api/history?device=dev&limit=50&before=7'],
  ['/usage', () => getUsage(), 'GET', '/api/usage'],
];

for (const [name, call, method, url] of cases) {
  test(`${name} calls ${method} ${url}`, async () => {
    calls.length = 0;
    await call();
    assert.equal(calls.length, 1);
    assert.equal(calls[0].method, method);
    assert.equal(calls[0].url, url);
  });
}

test('signIn sends the password as JSON', async () => {
  calls.length = 0;
  await signIn('pw');
  assert.deepEqual(calls[0].body, { password: 'pw' });
});

test('a 422 keeps the server field names, without values', async () => {
  reply = () => new Response(JSON.stringify({ error: 'invalid_input', fields: ['llm.model', 5] }), { status: 422 });
  await assert.rejects(api.post('/settings', {}), (err: unknown) => {
    if (!(err instanceof ApiFailure)) return false;
    assert.equal(err.status, 422);
    assert.equal(err.code, 'invalid_input');
    assert.deepEqual(err.fields, ['llm.model']);
    assert.equal(errorText(err), 'Some fields are not valid.');
    return true;
  });
  reply = () => new Response('{}', { status: 200 });
});

test('a 401 calls the session handler, except on /login', async () => {
  let expired = 0;
  onSessionExpired(() => expired++);
  reply = () => new Response('{}', { status: 401 });
  await assert.rejects(api.get('/status'));
  await assert.rejects(api.post('/login', {}));
  assert.equal(expired, 1);
  reply = () => new Response('{}', { status: 200 });
  onSessionExpired(() => {});
});

test('a 204 answer gives no body', async () => {
  reply = () => new Response(null, { status: 204 });
  assert.equal(await api.del('/boards/a'), undefined);
  reply = () => new Response('{}', { status: 200 });
});

test('errorText shows the mapped message, or the status when unknown', () => {
  assert.equal(errorText(new ApiFailure(0, 'network')), 'Cannot reach the server.');
  assert.equal(errorText(new ApiFailure(401, 'wrong_password')), 'Wrong password');
  assert.equal(errorText(new ApiFailure(500, 'http_500')), 'Request failed (500).');
});
