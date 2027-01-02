import test from 'node:test';
import assert from 'node:assert/strict';
import { firmwareText } from './firmware.ts';
import { MESSAGES } from './api.ts';
import type { BoardUpdate } from './boards.ts';

const upd = (over: Partial<BoardUpdate> = {}): BoardUpdate => ({
  installed: '1.0.0',
  needs_cable: false,
  stage: null,
  error: null,
  done: false,
  source: null,
  log: null,
  ...over,
});

test('firmwareText shows the install of the firmware, the progress is on the board', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app' })), { kind: 'info', text: 'Updating the firmware: the progress is on the board. Keep it on.', busy: true });
});

test('firmwareText shows the restart', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'restart' })), { kind: 'info', text: 'The board is restarting. This can take a minute.', busy: true });
});

test('firmwareText shows the download of the media', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'assets' })), { kind: 'info', text: 'Downloading media: the progress is on the board. Keep it on.', busy: true });
});

test('firmwareText shows the build, then the fetch from GitHub', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'build' })), { kind: 'info', text: 'Building the firmware. You can leave this page.', busy: true });
  assert.deepEqual(firmwareText(upd({ stage: 'fetch' })), { kind: 'info', text: 'Downloading the release from GitHub…', busy: true });
});

test('firmwareText explains a failed build and a lost builder', () => {
  assert.deepEqual(firmwareText(upd({ error: 'build_failed', log: 'x' })), { kind: 'failed', text: 'The build failed.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'builder_lost' })), { kind: 'failed', text: 'The build stopped before the end. Try again.', busy: false });
});

test('firmwareText takes the server texts for codes the page does not list', () => {
  assert.deepEqual(firmwareText(upd({ error: 'builder_off' })), { kind: 'failed', text: MESSAGES.builder_off, busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'github_unavailable' })), { kind: 'failed', text: MESSAGES.github_unavailable, busy: false });
});

test('firmwareText gives the stage before the error', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app', error: 'rolled_back' })), { kind: 'info', text: 'Updating the firmware: the progress is on the board. Keep it on.', busy: true });
});

test('firmwareText explains each known error code', () => {
  assert.deepEqual(firmwareText(upd({ error: 'not_started' })), { kind: 'failed', text: 'The board did not start the download. Try again.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'download_failed' })), { kind: 'failed', text: 'The download did not finish. The board kept its old firmware. Try again.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'rolled_back' })), { kind: 'failed', text: 'The new firmware did not work, so the board went back to the old one.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'assets_failed' })), { kind: 'failed', text: 'The firmware is installed, but the media (fonts, images, wake word) are not. Try again.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'no_answer' })), { kind: 'failed', text: 'The board has not answered since the update. Check that it is on.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'interrupted' })), { kind: 'failed', text: 'The update was interrupted. Try again.', busy: false });
});

test('firmwareText gives a generic failure for an unknown error code, even a prototype name', () => {
  assert.deepEqual(firmwareText(upd({ error: 'boom' })), { kind: 'failed', text: 'The update failed. Try again.', busy: false });
  assert.deepEqual(firmwareText(upd({ error: 'toString' })), { kind: 'failed', text: 'The update failed. Try again.', busy: false });
});

test('firmwareText asks for the cable when the board needs it', () => {
  assert.deepEqual(firmwareText(upd({ needs_cable: true })), { kind: 'warning', text: MESSAGES.needs_cable, busy: false });
});

test('firmwareText says when the install just finished', () => {
  assert.deepEqual(firmwareText(upd({ done: true })), { kind: 'ok', text: 'Firmware installed.', busy: false });
});

test('firmwareText says when the board has the firmware of this server', () => {
  assert.deepEqual(firmwareText(upd()), { kind: 'ok', text: 'The board has the firmware of this server.', busy: false });
});

test('firmwareText says nothing when the installed version is unknown', () => {
  assert.equal(firmwareText(upd({ installed: null })), null);
});
