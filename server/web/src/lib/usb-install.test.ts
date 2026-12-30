import test from 'node:test';
import assert from 'node:assert/strict';
import { install, InstallError, installErrorText, overallProgress, serverAddress, unsupportedReason, SERVER_PLACEHOLDER } from './usb-install.ts';

test('unsupportedReason needs a secure context first', () => {
  assert.equal(unsupportedReason({}, false), 'Installing over USB works only when this page is open on localhost or over HTTPS.');
  assert.equal(unsupportedReason({ serial: {} }, false), 'Installing over USB works only when this page is open on localhost or over HTTPS.');
});

test('unsupportedReason needs Web Serial', () => {
  assert.equal(unsupportedReason({}, true), 'This browser cannot use USB. Open this page in Chrome or Edge on a computer.');
  assert.equal(unsupportedReason({ serial: {} }, true), null);
});

test('serverAddress uses the LAN name of the page, else a placeholder on localhost', () => {
  assert.equal(serverAddress('192.168.1.10'), 'http://192.168.1.10:8001/xiaozhi/ota/');
  assert.equal(serverAddress('tha.example.com'), 'http://tha.example.com:8001/xiaozhi/ota/');
  for (const host of ['localhost', '127.0.0.1', '[::1]']) {
    assert.equal(serverAddress(host), `http://${SERVER_PLACEHOLDER}:8001/xiaozhi/ota/`);
  }
});

test('overallProgress counts the bytes of all the parts', () => {
  assert.equal(overallProgress([100, 300], 0, 0), 0);
  assert.equal(overallProgress([100, 300], 0, 50), 12);
  assert.equal(overallProgress([100, 300], 1, 0), 25);
  assert.equal(overallProgress([100, 300], 1, 150), 62);
  assert.equal(overallProgress([100, 300], 1, 300), 100);
});

test('overallProgress stays in 0-100 and handles no parts', () => {
  assert.equal(overallProgress([], 0, 0), 0);
  assert.equal(overallProgress([100], 0, 500), 100);
  assert.equal(overallProgress([100], 3, 0), 100);
});

test('installErrorText explains each install error', () => {
  assert.equal(installErrorText(new InstallError('port_busy')), 'The board is in use by another program or tab. Close it and try again.');
  assert.equal(installErrorText(new InstallError('no_answer')), 'The board does not answer. Unplug it, hold BOOT while you plug it back in, then try again.');
  assert.equal(installErrorText(new InstallError('wrong_board')), 'This is not a Freenove ESP32-S3 board with 16 MB of memory. Nothing was written.');
  assert.equal(installErrorText(new InstallError('write_failed')), 'The installation stopped. The board may not start until you install again: leave it connected and try again.');
});

test('installErrorText falls back to the generic text', () => {
  assert.equal(installErrorText(new Error('boom')), 'Something went wrong. Reload the page.');
});

test('installErrorText says the board was unplugged', () => {
  assert.equal(installErrorText(new InstallError('unplugged')), 'The board was unplugged. Connect it and press the button again: the build is ready.');
});

test('install downloads the parts of the chosen source and version before it opens the port', async () => {
  const realFetch = globalThis.fetch;
  const calls: string[] = [];
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    if (String(url).endsWith('/github/1.0.0')) return Response.json({ version: '1.0.0', parts: [{ name: 'app.bin', address: 0, size: 3 }] });
    return new Response(new Uint8Array([1, 2, 3]));
  };
  const port = {
    open: async () => {
      calls.push('open');
      throw new Error('busy');
    },
  } as unknown as SerialPort;
  try {
    await assert.rejects(install(port, 'github', '1.0.0', () => {}), { code: 'port_busy' });
  } finally {
    globalThis.fetch = realFetch;
  }
  assert.deepEqual(calls, ['/api/firmware/github/1.0.0', '/api/firmware/github/1.0.0/app.bin', 'open']);
});
