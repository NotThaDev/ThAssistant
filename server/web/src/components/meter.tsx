import { cn } from '@/lib/utils';

const FILL = {
  primary: 'bg-primary',
  ok: 'bg-success',
  warning: 'bg-warning',
  failed: 'bg-destructive',
} as const;

export function Meter({
  label,
  value,
  min,
  max,
  text,
  kind = 'primary',
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  text: string;
  kind?: keyof typeof FILL;
}) {
  const share = max > min ? ((value - min) / (max - min)) * 100 : 0;
  const width = Math.min(100, Math.max(0, share));
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuetext={text}
      className="h-2 w-full overflow-hidden rounded-full bg-muted"
    >
      <div className={cn('h-full rounded-full motion-safe:transition-[width]', FILL[kind])} style={{ width: width + '%' }} />
    </div>
  );
}
