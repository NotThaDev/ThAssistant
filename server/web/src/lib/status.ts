import { api } from './api.ts';

export type KeySource = 'db' | 'env' | 'none' | 'unreadable' | 'not_needed';

export interface Status {
  db: 'ok' | 'error';
  key_source: KeySource | null; // null when the DB is down
  last_answer_at: string | null;
}

export function getStatus() {
  return api.get<Status>('/status');
}
