import test from 'node:test';
import assert from 'node:assert/strict';
import { firmwareText } from './firmware.ts';
import { MESSAGES } from './api.ts';
import type { BoardUpdate } from './boards.ts';

const upd = (over: Partial<BoardUpdate> = {}): BoardUpdate => ({
  installed: '1.0.0',
  needs_cable: false,
  stage: null,
  progress: null,
  error: null,
  done: false,
  source: null,
  log: null,
  ...over,
});

test('firmwareText shows the download of the firmware with its percentage', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app', progress: 42 })), { kind: 'info', text: 'Downloading the firmware: 42%. Keep the board on.', busy: true, percent: 42 });
});

test('firmwareText shows the restart', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'restart' })), { kind: 'info', text: 'The board is restarting. This can take a minute.', busy: true, percent: null });
});

test('firmwareText shows the download of fonts, images and wake word', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'assets', progress: 42 })), { kind: 'info', text: 'Downloading fonts, images and wake word: 42%. Keep the board on.', busy: true, percent: 42 });
});

test('firmwareText shows the build, then the fetch from GitHub, with or without a percentage', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'build', progress: 0 })), { kind: 'info', text: 'Preparing the build…', busy: true, percent: null });
  assert.deepEqual(firmwareText(upd({ stage: 'build', progress: 45 })), { kind: 'info', text: 'Building the firmware: 45%. You can leave this page.', busy: true, percent: 45 });
  assert.deepEqual(firmwareText(upd({ stage: 'fetch' })), { kind: 'info', text: 'Downloading the release from GitHub…', busy: true, percent: null });
});

test('firmwareText explains a failed build and a lost builder', () => {
  assert.deepEqual(firmwareText(upd({ error: 'build_failed', log: 'x' })), { kind: 'failed', text: 'The build failed.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'builder_lost' })), { kind: 'failed', text: 'The build stopped before the end. Try again.', busy: false, percent: null });
});

test('firmwareText takes the server texts for codes the page does not list', () => {
  assert.deepEqual(firmwareText(upd({ error: 'builder_off' })), { kind: 'failed', text: MESSAGES.builder_off, busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'github_unavailable' })), { kind: 'failed', text: MESSAGES.github_unavailable, busy: false, percent: null });
});

test('firmwareText gives the stage before the error', () => {
  assert.deepEqual(firmwareText(upd({ stage: 'app', progress: 5, error: 'rolled_back' })), { kind: 'info', text: 'Downloading the firmware: 5%. Keep the board on.', busy: true, percent: 5 });
});

test('firmwareText explains each known error code', () => {
  assert.deepEqual(firmwareText(upd({ error: 'not_started' })), { kind: 'failed', text: 'The board did not start the download. Try again.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'download_failed' })), { kind: 'failed', text: 'The download did not finish. The board kept its old firmware. Try again.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'rolled_back' })), { kind: 'failed', text: 'The new firmware did not work, so the board went back to the old one.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'assets_failed' })), { kind: 'failed', text: 'The firmware is installed, but fonts, images or wake word are not. Try again.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'no_answer' })), { kind: 'failed', text: 'The board has not answered since the update. Check that it is on.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'interrupted' })), { kind: 'failed', text: 'The update was interrupted. Try again.', busy: false, percent: null });
});

test('firmwareText gives a generic failure for an unknown error code, even a prototype name', () => {
  assert.deepEqual(firmwareText(upd({ error: 'boom' })), { kind: 'failed', text: 'The update failed. Try again.', busy: false, percent: null });
  assert.deepEqual(firmwareText(upd({ error: 'toString' })), { kind: 'failed', text: 'The update failed. Try again.', busy: false, percent: null });
});

test('firmwareText asks for the cable when the board needs it', () => {
  assert.deepEqual(firmwareText(upd({ needs_cable: true })), { kind: 'warning', text: MESSAGES.needs_cable, busy: false, percent: null });
});

test('firmwareText says when the install just finished', () => {
  assert.deepEqual(firmwareText(upd({ done: true })), { kind: 'ok', text: 'Firmware installed.', busy: false, percent: null });
});

test('firmwareText says when the board has the firmware of this server', () => {
  assert.deepEqual(firmwareText(upd()), { kind: 'ok', text: 'The board has the firmware of this server.', busy: false, percent: null });
});

test('firmwareText says nothing when the installed version is unknown', () => {
  assert.equal(firmwareText(upd({ installed: null })), null);
});
