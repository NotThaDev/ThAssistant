import test from 'node:test';
import assert from 'node:assert/strict';
import { KEY_TEXT, batteryKind, chargeText, compactInt, costText, formatDate, formatDay, formatInt, formatJson, kbText, linePoints, memoryKind, resetText, spanText, temperatureKind, timerText, uptimeText, wifiKind, wifiText } from './format.ts';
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
  state: 'listening',
  charging: null,
  usb: null,
  uptime: null,
  reset_reason: null,
  heap_free: null,
  heap_min: null,
  heap_total: null,
  temperature: null,
  ssid: null,
  ip: null,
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
  assert.equal(wifiText(-61), 'Fair (-61 dBm)');
  assert.equal(wifiText(-75), 'Fair (-75 dBm)');
  assert.equal(wifiText(-76), 'Weak (-76 dBm)');
});

test('wifiKind uses -60 and -75 dBm as the limits', () => {
  assert.equal(wifiKind(-60), 'ok');
  assert.equal(wifiKind(-61), 'warning');
  assert.equal(wifiKind(-75), 'warning');
  assert.equal(wifiKind(-76), 'failed');
});

test('temperatureKind uses 70 and 85 degrees as the limits', () => {
  assert.equal(temperatureKind(69), 'ok');
  assert.equal(temperatureKind(70), 'warning');
  assert.equal(temperatureKind(84), 'warning');
  assert.equal(temperatureKind(85), 'failed');
});

test('memoryKind uses 40 KB and 20 KB as the limits', () => {
  assert.equal(memoryKind(40 * 1024), 'ok');
  assert.equal(memoryKind(40 * 1024 - 1), 'warning');
  assert.equal(memoryKind(20 * 1024), 'warning');
  assert.equal(memoryKind(20 * 1024 - 1), 'failed');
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

test('uptimeText picks the largest unit that fits', () => {
  assert.equal(uptimeText(null), '—');
  assert.equal(uptimeText(45), 'Less than a minute');
  assert.equal(uptimeText(300), '5 min');
  assert.equal(uptimeText(7500), '2 h 5 min');
  assert.equal(uptimeText(90000), '1 d 1 h');
});

test('kbText rounds bytes to kilobytes', () => {
  assert.equal(kbText(null), '—');
  assert.equal(kbText(86016), '84 KB');
});

test('resetText maps known firmware reasons and capitalizes unknown ones', () => {
  assert.deepEqual(resetText(null), ['', '—']);
  assert.deepEqual(resetText('power-on'), ['info', 'Powered on']);
  assert.deepEqual(resetText('task watchdog'), ['warning', 'Got stuck and restarted']);
  assert.deepEqual(resetText('brownout'), ['warning', 'Power was too low']);
  assert.deepEqual(resetText('constructor'), ['info', 'Constructor']);
  assert.deepEqual(resetText('something new'), ['info', 'Something new']);
});

test('batteryKind uses 15 and 35 percent as the limits', () => {
  assert.equal(batteryKind(15), 'failed');
  assert.equal(batteryKind(16), 'warning');
  assert.equal(batteryKind(35), 'warning');
  assert.equal(batteryKind(36), 'ok');
});

test('linePoints is empty without values and fills the width', () => {
  assert.deepEqual(linePoints([], 300, 50), []);
  assert.deepEqual(linePoints([[0, null]], 300, 50), []);
  assert.deepEqual(linePoints([[0, 5], [50, 5], [100, 5]], 300, 50), ['0,25 150,25 300,25']); // flat: middle
  assert.deepEqual(linePoints([[7, 5]], 300, 50), ['300,25']);
});

test('linePoints puts the lowest value at the bottom and the highest at the top', () => {
  assert.deepEqual(linePoints([[0, 1], [150, 3], [300, 2]], 300, 50), ['0,48 150,2 300,25']);
});

test('linePoints keeps a small change small', () => {
  assert.deepEqual(linePoints([[0, 39], [300, 40]], 300, 50, 10), ['0,27.3 300,22.7']);
  assert.deepEqual(linePoints([[0, 30], [300, 50]], 300, 50, 10), ['0,48 300,2']);
});

test('linePoints starts a new line after each missing value', () => {
  assert.deepEqual(linePoints([[0, 1], [100, null], [200, 2], [300, 3]], 300, 50), ['0,48', '200,25 300,2']);
});

test('spanText says how much data there is', () => {
  assert.equal(spanText(20), 'Last 20 seconds of data');
  assert.equal(spanText(60), 'Last minute of data');
  assert.equal(spanText(298), 'Last 5 minutes of data');
});

test('chargeText trusts USB before the estimate', () => {
  assert.equal(chargeText(true, false), 'Connected to a computer by USB');
  assert.equal(chargeText(false, true), 'Charging (estimated)');
  assert.equal(chargeText(null, false), 'Not charging (estimated)');
  assert.equal(chargeText(null, null), '');
});
