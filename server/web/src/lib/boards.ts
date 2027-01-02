import { api } from './api.ts';
import type { Source } from './firmware-source.ts';

export type ThaState = 'waiting' | 'listening' | 'thinking' | 'speaking'; // waiting = for the wake word

export interface BoardLive {
  volume: number;
  brightness: number;
  battery: number | null;
  rssi: number | null;
  firmware: string;
  timer: number | null; // seconds left; 0 = time is over; null = no timer
  ringing: boolean;
  state: ThaState;
  charging: boolean | null;
  usb: boolean | null; // a computer is connected; false with a wall charger
  uptime: number | null; // seconds
  reset_reason: string | null;
  heap_free: number | null; // bytes
  heap_min: number | null;
  heap_total: number | null;
  temperature: number | null; // °C
  ssid: string | null;
  ip: string | null;
}

export interface BoardUpdate {
  installed: string | null;
  needs_cable: boolean; // the board must be flashed over USB once
  stage: null | 'build' | 'fetch' | 'app' | 'restart' | 'assets';
  error: string | null; // code, see lib/firmware.ts
  done: boolean;
  source: Source | null; // where the update comes from
  log: string | null; // the error lines of a failed build
}

export interface Board {
  id: string;
  created_at: string;
  last_seen: string | null;
  live: BoardLive | null; // null = not connected
  update: BoardUpdate;
}

export type Command =
  | { volume: number }
  | { brightness: number }
  | { wake: true }
  | { sleep: true }
  | { stop_ringing: true }
  | { dashboard: 'meteo' | 'orologio' | 'consumi' | 'stato' | 'none' };

export function getBoards() {
  return api.get<Board[]>('/boards');
}

export function pairBoard(code: string) {
  return api.post('/boards', { code });
}

export function removeBoard(id: string) {
  return api.del('/boards/' + encodeURIComponent(id));
}

export function sendCommand(id: string, cmd: Command) {
  return api.post('/boards/' + encodeURIComponent(id) + '/command', cmd);
}

export function sendMessage(id: string, text: string) {
  return api.post('/boards/' + encodeURIComponent(id) + '/message', { text });
}

// The server answers at once and does the build, the download and the install itself.
export function updateFirmware(id: string, source: Source, version?: string) {
  return api.post('/boards/' + encodeURIComponent(id) + '/update', source === 'github' ? { source, version } : { source });
}
