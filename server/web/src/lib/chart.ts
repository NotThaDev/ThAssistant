export type LimitLevel = 'normal' | 'warning' | 'danger';

// used is the share of the limit spent, 0..100; a limit of 0 or less counts as fully used.
export function limitLevel(remaining: number, limit: number): { used: number; level: LimitLevel } {
  const raw = limit > 0 ? ((limit - remaining) / limit) * 100 : 100;
  const used = Math.min(100, Math.max(0, raw));
  const level: LimitLevel = used >= 90 ? 'danger' : used >= 75 ? 'warning' : 'normal';
  return { used, level };
}

// The limit fits the scale when it is at most twice the highest bar, so the bars stay readable.
export function limitFits(limit: number, highest: number) {
  return highest > 0 && limit <= highest * 2;
}
