import test from 'node:test';
import assert from 'node:assert/strict';
import { KEY_TEXT, compactInt, costText, formatDay, formatDate, formatInt, formatJson, timerText, wifiText } from './format.ts';
import type { BoardLive } from './boards.ts';
import type { UsageRow } from './usage.ts';

const row = (over: Partial<UsageRow> = {}): UsageRow => ({
  requests: 1,
  prompt_tokens: 10,
  completion_tokens: 5,
  cost_usd: 0.5,
  cost_partial: false,
  ...over,
});

const live = (over: Partial<BoardLive> = {}): BoardLive => ({
  volume: 5,
  brightness: 5,
  battery: null,
  rssi: null,
  firmware: '1.0',
  timer: null,
  ringing: false,
  awake: true,
  ...over,
});

test('formatDate returns the text unchanged when it is not a date', () => {
  assert.equal(formatDate('not a date'), 'not a date');
  assert.notEqual(formatDate('2026-01-02T10:00:00Z'), '2026-01-02T10:00:00Z');
});

test('formatInt groups thousands and shows 0 for missing values', () => {
  assert.equal(formatInt(1234567), '1,234,567');
  assert.equal(formatInt(0), '0');
});

test('costText shows unknown, 4 decimals below 1 USD, 2 decimals otherwise, and partial', () => {
  assert.equal(costText(row({ cost_usd: null })), 'unknown');
  assert.equal(costText(row({ cost_usd: 0.5 })), '$0.5000');
  assert.equal(costText(row({ cost_usd: 2.5 })), '$2.50');
  assert.equal(costText(row({ cost_usd: 2.5, cost_partial: true })), '$2.50 + unknown');
});

test('wifiText gives the level with the 60 and 75 dBm thresholds', () => {
  assert.equal(wifiText(null), '—');
  assert.equal(wifiText(-60), 'Strong (-60 dBm)');
  assert.equal(wifiText(-75), 'Good (-75 dBm)');
  assert.equal(wifiText(-76), 'Weak (-76 dBm)');
});

test('timerText covers no board, ringing, no timer, time over and minutes with seconds', () => {
  assert.equal(timerText(null), '—');
  assert.equal(timerText(live({ ringing: true, timer: 30 })), 'Ringing');
  assert.equal(timerText(live({ timer: null })), 'None');
  assert.equal(timerText(live({ timer: 0 })), 'Time is over');
  assert.equal(timerText(live({ timer: 65 })), '1:05 left');
});

test('formatJson keeps strings and writes null as null', () => {
  assert.equal(formatJson('{"a":1}'), '{"a":1}');
  assert.equal(formatJson(null), 'null');
});

test('KEY_TEXT maps each key source to its message', () => {
  assert.deepEqual(KEY_TEXT.env, ['ok', 'From .env']);
  assert.deepEqual(KEY_TEXT.none, ['failed', 'Missing']);
});

test('formatDay gives the day and month without moving the date', () => {
  assert.equal(formatDay('2026-12-28'), '28 Dec');
});

test('compactInt shortens big numbers', () => {
  assert.equal(compactInt(54040), '54k'); // en-GB writes the thousands suffix in lower case
});
