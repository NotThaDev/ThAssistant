import test from 'node:test';
import assert from 'node:assert/strict';
import { summary, unencrypted, type Access } from './access.ts';

const base: Access = {
  mode: 'local',
  network: null,
  domain: '',
  has_token: false,
  state: 'idle',
  error: null,
  expires: null,
  url: null,
  network_port: 8000,
  password_ok: true,
  here: 'local',
};
const a = (over: Partial<Access>): Access => ({ ...base, ...over });

test('local, network not chosen: info', () => {
  assert.deepEqual(summary(a({})), {
    kind: 'info',
    title: 'Only this computer, for now',
    text: 'Choose below if other devices at home can open this page.',
  });
});

test('local, network on: warning with the port', () => {
  assert.deepEqual(summary(a({ network: true, network_port: 9000 })), {
    kind: 'warning',
    title: 'Home network, not encrypted',
    text: 'Every device on your network can open this page with the password, at http://<address of this computer>:9000',
  });
});

test('local, network off: ok', () => {
  assert.deepEqual(summary(a({ network: false })), {
    kind: 'ok',
    title: 'Only this computer',
    text: 'No other device can open this page.',
  });
});

test('while the certificate is being requested: info, in any mode', () => {
  assert.deepEqual(summary(a({ mode: 'cloudflare', network: true, state: 'working' })), {
    kind: 'info',
    title: 'Getting the certificate',
    text: 'It can take a few minutes. Until then nothing changes.',
  });
});

test('cloudflare with expiry: ok, date in en-GB', () => {
  assert.deepEqual(summary(a({ mode: 'cloudflare', expires: '2027-03-31T12:00:00Z', url: 'https://tha.example.com:8443' })), {
    kind: 'ok',
    title: 'Home network, encrypted',
    text: 'Every device on your network can open this page with the password. Certificate valid until 31 March 2027.',
  });
});

test('cloudflare failed with expiry: failed, works until the date', () => {
  assert.deepEqual(summary(a({ mode: 'cloudflare', state: 'failed', error: 'x', expires: '2027-03-31T12:00:00Z' })), {
    kind: 'failed',
    title: 'The certificate was not renewed',
    text: 'It works until 31 March 2027.',
  });
});

test('cloudflare failed without expiry: HTTPS is down', () => {
  assert.deepEqual(summary(a({ mode: 'cloudflare', state: 'failed', error: 'rate_limited' })), {
    kind: 'failed',
    title: 'The certificate was not renewed',
    text: 'HTTPS does not work now. Use http://localhost:8000 on this computer.',
  });
});

test('a renewal with a valid certificate still says encrypted', () => {
  assert.equal(summary(a({ mode: 'cloudflare', state: 'working', expires: '2027-03-31T12:00:00Z' })).kind, 'ok');
});

test('unencrypted: only plain http outside this computer', () => {
  assert.equal(unencrypted({ protocol: 'http:', hostname: '192.168.1.20' }), true);
  assert.equal(unencrypted({ protocol: 'http:', hostname: 'tha.local' }), true);
  assert.equal(unencrypted({ protocol: 'http:', hostname: 'localhost' }), false);
  assert.equal(unencrypted({ protocol: 'http:', hostname: '127.0.0.1' }), false);
  assert.equal(unencrypted({ protocol: 'http:', hostname: '[::1]' }), false);
  assert.equal(unencrypted({ protocol: 'https:', hostname: 'tha.example.com' }), false);
});

test('a failed new domain does not say that the old certificate was not renewed', () => {
  const s = summary(a({ mode: 'cloudflare', state: 'setup_failed', error: 'certificate_failed', expires: '2027-03-31T12:00:00Z' }));
  assert.equal(s.title, 'Home network, encrypted');
});

test('a short password closes the network, whatever was chosen', () => {
  for (const mode of ['local', 'cloudflare'] as const) {
    const s = summary(a({ mode, network: true, password_ok: false }));
    assert.equal(s.kind, 'warning');
    assert.match(s.title, /^Closed to the network/);
  }
});
