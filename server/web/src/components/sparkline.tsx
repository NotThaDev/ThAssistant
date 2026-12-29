import { linePoints, spanText, type Level } from '@/lib/format';
import { cn } from '@/lib/utils';

const WIDTH = 300;
const HEIGHT = 60;

// text-primary has too little contrast on the dark card, so dark mode uses ring (8:1).
const LINE = {
  ok: 'text-success',
  warning: 'text-warning',
  failed: 'text-destructive',
} as const;

export function Sparkline({
  label,
  samples,
  minRange,
  format,
  kind,
}: {
  label: string;
  samples: [number, number | null][];
  minRange: number; // the smallest height of the scale, in the unit of the values
  format: (value: number) => string;
  kind?: Level;
}) {
  const values = samples.flatMap(([, v]) => (v === null ? [] : [v]));
  if (values.length < 2) return <p className="text-sm text-muted-foreground">Collecting data</p>;
  const low = Math.min(...values);
  const high = Math.max(...values);
  return (
    <div className="mt-4 space-y-2">
      <svg
        role="img"
        aria-label={label}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        className={cn('h-12 w-full', kind ? LINE[kind] : 'text-primary dark:text-ring')}
      >
        {linePoints(samples, WIDTH, HEIGHT, minRange).map((points) => (
          <polyline
            key={points}
            points={points}
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>
      <p className="flex flex-wrap justify-between gap-x-4 text-sm text-muted-foreground">
        <span>
          Lowest <span className="text-base font-semibold text-foreground">{format(low)}</span>
        </span>
        <span>
          Highest <span className="text-base font-semibold text-foreground">{format(high)}</span>
        </span>
      </p>
      <p className="text-xs text-muted-foreground">{spanText(samples[samples.length - 1][0] - samples[0][0])}</p>
    </div>
  );
}
