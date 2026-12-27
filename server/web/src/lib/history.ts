import { api } from './api.ts';

export interface Turn {
  id: number;
  created_at: string;
  question: string | null;
  tools: { name: string; arguments: string; result: string | null }[];
  answer: string | null;
  source: 'ai' | 'local' | null;
}

export interface History {
  turns: Turn[];
  next_before: number | null;
}

export interface Device {
  id: string;
  last_seen: string;
}

export function getDevices() {
  return api.get<Device[]>('/devices');
}

export function getHistory(device: string, limit: number, before?: number | null) {
  const path = '/history?device=' + encodeURIComponent(device) + '&limit=' + limit +
    (before ? '&before=' + encodeURIComponent(before) : '');
  return api.get<History>(path);
}
