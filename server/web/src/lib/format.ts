import type { BoardLive, ThaState } from './boards.ts';
import type { Message } from './message.ts';
import type { KeySource } from './status.ts';
import type { UsageRow } from './usage.ts';

export const STATE_TEXT: Record<ThaState, string> = {
  waiting: 'Waiting',
  listening: 'Listening',
  thinking: 'Thinking',
  speaking: 'Speaking',
};

export const KEY_TEXT: Record<KeySource, Message> = {
  db: ['ok', 'Saved on this page'],
  env: ['ok', 'From .env'],
  not_needed: ['info', 'Not needed'],
  none: ['failed', 'Missing'],
  unreadable: ['failed', 'Unreadable'],
};

export function formatDate(value: string) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

export function formatInt(n: number) {
  return Number(n || 0).toLocaleString('en-GB');
}

// Days are already in Europe/Rome and must not move, so the date is read as UTC.
export function formatDay(date: string) {
  return new Date(date + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
}

export function compactInt(n: number) {
  return n.toLocaleString('en-GB', { notation: 'compact', maximumFractionDigits: 1 });
}

export function costText(row: UsageRow) {
  if (row.cost_usd == null) return 'unknown';
  const v = Number(row.cost_usd);
  return '$' + (v < 1 ? v.toFixed(4) : v.toFixed(2)) + (row.cost_partial ? ' + unknown' : '');
}

export function wifiText(rssi: number | null) {
  if (rssi === null) return '—';
  const word = { ok: 'Strong', warning: 'Fair', failed: 'Weak' }[wifiKind(rssi)];
  return word + ' (' + rssi + ' dBm)';
}

export function timerText(live: BoardLive | null) {
  if (!live) return '—';
  if (live.ringing) return 'Ringing';
  if (live.timer === null) return 'None';
  if (live.timer === 0) return 'Time is over';
  const m = Math.floor(live.timer / 60);
  const s = String(live.timer % 60).padStart(2, '0');
  return m + ':' + s + ' left';
}

export function formatJson(value: string | null) {
  if (typeof value === 'string') return value;
  return JSON.stringify(value, null, 2) ?? '';
}

export function uptimeText(seconds: number | null) {
  if (seconds === null) return '—';
  if (seconds < 60) return 'Less than a minute';
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days) return days + ' d ' + hours + ' h';
  if (hours) return hours + ' h ' + minutes + ' min';
  return minutes + ' min';
}

export function kbText(bytes: number | null) {
  return bytes === null ? '—' : Math.round(bytes / 1024) + ' KB';
}

// Known reasons come from the firmware; a Map avoids inherited keys such as "constructor".
const RESET_TEXT = new Map<string, Message>([
  ['power-on', ['info', 'Powered on']],
  ['software restart', ['info', 'Restarted by the software']],
  ['USB peripheral', ['info', 'Restarted over USB']],
  ['panic or exception', ['warning', 'Crashed']],
  ['interrupt watchdog', ['warning', 'Got stuck and restarted']],
  ['task watchdog', ['warning', 'Got stuck and restarted']],
  ['other watchdog', ['warning', 'Got stuck and restarted']],
  ['CPU lockup', ['warning', 'Got stuck and restarted']],
  ['brownout', ['warning', 'Power was too low']],
  ['power glitch', ['warning', 'Power was too low']],
]);

export function resetText(reason: string | null): Message {
  if (reason === null) return ['', '—'];
  return RESET_TEXT.get(reason) ?? ['info', reason.charAt(0).toUpperCase() + reason.slice(1)];
}

export type Level = 'ok' | 'warning' | 'failed';

export function batteryKind(percent: number): Level {
  if (percent <= 15) return 'failed';
  if (percent <= 35) return 'warning';
  return 'ok';
}

export function wifiKind(rssi: number): Level {
  if (rssi >= -60) return 'ok';
  if (rssi >= -75) return 'warning';
  return 'failed';
}

export function temperatureKind(celsius: number): Level {
  if (celsius >= 85) return 'failed';
  if (celsius >= 70) return 'warning';
  return 'ok';
}

export function memoryKind(bytes: number): Level {
  if (bytes >= 40 * 1024) return 'ok';
  if (bytes >= 20 * 1024) return 'warning';
  return 'failed';
}

const PAD = 2;

// One SVG points string per run of values without a gap. The line fills the width, from the oldest sample to the newest.
// minRange keeps a change of one degree from looking like a jump.
export function linePoints(samples: [number, number | null][], width: number, height: number, minRange = 0): string[] {
  const values = samples.flatMap(([, v]) => (v === null ? [] : [v]));
  if (values.length === 0) return [];
  const oldest = samples[0][0];
  const span = samples[samples.length - 1][0] - oldest;
  const middle = (Math.min(...values) + Math.max(...values)) / 2;
  const range = Math.max(Math.max(...values) - Math.min(...values), minRange);
  const x = (t: number) => (span === 0 ? width : (width * (t - oldest)) / span);
  const y = (v: number) => height / 2 - (range === 0 ? 0 : ((v - middle) / range) * (height - 2 * PAD));
  const round = (n: number) => Math.round(n * 10) / 10;
  const runs: string[][] = [[]];
  for (const [t, v] of samples) {
    if (v === null) {
      runs.push([]);
      continue;
    }
    runs[runs.length - 1].push(round(x(t)) + ',' + round(y(v)));
  }
  return runs.filter((run) => run.length > 0).map((run) => run.join(' '));
}

export function spanText(seconds: number) {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return 'Last ' + seconds + ' seconds of data';
  return minutes === 1 ? 'Last minute of data' : 'Last ' + minutes + ' minutes of data';
}

// USB is certain but sees only a computer; charging is guessed from the battery readings.
export function chargeText(usb: boolean | null, charging: boolean | null) {
  if (usb) return 'Connected to a computer by USB';
  if (charging === null) return '';
  return charging ? 'Charging (estimated)' : 'Not charging (estimated)';
}
