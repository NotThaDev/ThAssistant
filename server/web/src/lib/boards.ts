import { api } from './api.ts';

export interface BoardLive {
  volume: number;
  brightness: number;
  battery: number | null;
  rssi: number | null;
  firmware: string;
  timer: number | null; // seconds left; 0 = time is over; null = no timer
  ringing: boolean;
  awake: boolean;
}

export interface Board {
  id: string;
  created_at: string;
  last_seen: string | null;
  live: BoardLive | null; // null = not connected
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
