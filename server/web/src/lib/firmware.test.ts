import test from 'node:test';
import assert from 'node:assert/strict';
import { firmwareText } from './firmware.ts';
import { MESSAGES } from './api.ts';
import type { BoardUpdate } from './boards.ts';

const upd = (over: Partial<BoardUpdate> = {}): BoardUpdate => ({
  available: '1.0.0',
  installed: '1.0.0',
  outdated: false,
  needs_cable: false,
  stage: null,
  progress: null,
  error: null,
  done: false,
  ...over,
});

test('firmwareText shows the download of the firmware with its percentage', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app', progress: 42 })), { kind: 'info', text: 'Downloading the firmware: 42%. Keep the board on.' });
});

test('firmwareText shows the restart', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'restart' })), { kind: 'info', text: 'The board is restarting. This can take a minute.' });
});

test('firmwareText shows the download of fonts, images and wake word', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'assets', progress: 42 })), { kind: 'info', text: 'Downloading fonts, images and wake word: 42%. Keep the board on.' });
});

test('firmwareText gives the stage before the error', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app', progress: 5, error: 'rolled_back' })), { kind: 'info', text: 'Downloading the firmware: 5%. Keep the board on.' });
});

test('firmwareText explains each known error code', () => {
  assert.deepEqual(firmwareText(upd({ error: 'not_started' })), { kind: 'failed', text: 'The board did not start the download. Try again.' });
  assert.deepEqual(firmwareText(upd({ error: 'download_failed' })), { kind: 'failed', text: 'The download did not finish. The board kept its old firmware. Try again.' });
  assert.deepEqual(firmwareText(upd({ error: 'rolled_back' })), { kind: 'failed', text: 'The new firmware did not work, so the board went back to the old one.' });
  assert.deepEqual(firmwareText(upd({ error: 'assets_failed' })), { kind: 'failed', text: 'The firmware is installed, but fonts, images or wake word are not. Try again.' });
  assert.deepEqual(firmwareText(upd({ error: 'no_answer' })), { kind: 'failed', text: 'The board has not answered since the update. Check that it is on.' });
  assert.deepEqual(firmwareText(upd({ error: 'interrupted' })), { kind: 'failed', text: 'The server restarted during the update. Try again.' });
});

test('firmwareText gives a generic failure for an unknown error code, even a prototype name', () => {
  assert.deepEqual(firmwareText(upd({ error: 'boom' })), { kind: 'failed', text: 'The update failed. Try again.' });
  assert.deepEqual(firmwareText(upd({ error: 'toString' })), { kind: 'failed', text: 'The update failed. Try again.' });
});

test('firmwareText says when no firmware is published', () => {
  assert.deepEqual(firmwareText(upd({ available: null })), { kind: 'info', text: 'No firmware has been published for this server yet.' });
});

test('firmwareText asks for the cable when the board needs it', () => {
  assert.deepEqual(firmwareText(upd({ needs_cable: true, outdated: true })), { kind: 'warning', text: MESSAGES.needs_cable });
});

test('firmwareText says when the install just finished', () => {
  assert.deepEqual(firmwareText(upd({ done: true })), { kind: 'ok', text: 'Firmware installed.' });
});

test('firmwareText says when a new firmware is available', () => {
  assert.deepEqual(firmwareText(upd({ outdated: true, installed: '0.9.0' })), { kind: 'info', text: 'A new firmware is available.' });
});

test('firmwareText says when the board has the firmware of this server', () => {
  assert.deepEqual(firmwareText(upd()), { kind: 'ok', text: 'The board has the firmware of this server.' });
});

test('firmwareText says nothing when the installed version is unknown and no update is due', () => {
  assert.equal(firmwareText(upd({ available: '1.0.0', installed: null })), null);
});
