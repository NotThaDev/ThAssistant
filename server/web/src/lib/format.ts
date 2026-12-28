import type { BoardLive } from './boards.ts';
import type { Message } from './message.ts';
import type { KeySource } from './status.ts';
import type { UsageRow } from './usage.ts';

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

export function costText(row: UsageRow) {
  if (row.cost_usd == null) return 'unknown';
  const v = Number(row.cost_usd);
  return '$' + (v < 1 ? v.toFixed(4) : v.toFixed(2)) + (row.cost_partial ? ' + unknown' : '');
}

export function wifiText(rssi: number | null) {
  if (rssi === null) return '—';
  const level = rssi >= -60 ? 'Strong' : rssi >= -75 ? 'Good' : 'Weak';
  return level + ' (' + rssi + ' dBm)';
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
