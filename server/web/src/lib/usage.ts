import { api } from './api.ts';

export interface UsageRow {
  requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number | null; // null = no known price
  cost_partial: boolean;
}

export interface Usage {
  today: UsageRow;
  last_30_days: UsageRow;
  days: (UsageRow & { date: string })[];
  remaining_requests: number | null;
}

export function getUsage() {
  return api.get<Usage>('/usage');
}
