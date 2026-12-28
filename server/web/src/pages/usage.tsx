import { useEffect, useState } from 'react';
import { DayChart } from '@/components/day-chart';
import { Live, MessageText } from '@/components/message';
import { Loading, UsageSkeleton } from '@/components/skeletons';
import { Card, CardContent } from '@/components/ui/card';
import { errorText } from '@/lib/api';
import { limitLevel, type LimitLevel } from '@/lib/chart';
import { compactInt, costText, formatDate, formatInt } from '@/lib/format';
import type { Message } from '@/lib/message';
import { getUsage, type Usage, type UsageRow } from '@/lib/usage';

// The scrolling box is the focusable one, so a wide table can be read with the keyboard.
const HEAD = 'h-10 px-2 text-left align-middle font-medium whitespace-nowrap text-foreground';
const HEAD_NUM = HEAD.replace('text-left', 'text-right');
const CELL = 'p-2 align-middle whitespace-nowrap';
const CELL_NUM = 'p-2 text-right align-middle whitespace-nowrap tabular-nums';

export function UsagePage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<Message | null>(null);

  useEffect(() => {
    let alive = true; // false after unmount: a late answer must not write
    getUsage().then(
      (u) => {
        if (alive) setUsage(u);
      },
      (err: unknown) => {
        if (alive) setError(['failed', errorText(err)]);
      },
    );
    return () => {
      alive = false;
    };
  }, []);

  const days = usage?.days.filter((d) => d.requests > 0) ?? [];

  return (
    <>
      <h1 className="text-2xl font-semibold">Usage</h1>
      <Live message={error} />
      <Loading active={usage === null && !error}>
        <UsageSkeleton />
      </Loading>

      {usage && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Tile label="Requests today" value={formatInt(usage.today.requests)} />
            <Tile label="Tokens today" value={compactInt(usage.today.prompt_tokens + usage.today.completion_tokens)} />
            <Tile label="Estimated cost this month" value={costText(usage.this_month)} />
          </div>

          {usage.remaining_requests !== null && usage.limit_requests !== null && usage.limits_at !== null && (
            <LimitCard remaining={usage.remaining_requests} limit={usage.limit_requests} at={usage.limits_at} />
          )}

          {days.length > 0 ? (
            <>
              <div className="grid gap-4 lg:grid-cols-2">
                <DayChart
                  title="Requests by day"
                  data={usage.days}
                  series={[{ key: 'requests', label: 'Requests', fill: 'var(--chart-1)' }]}
                  limit={usage.limit_requests}
                />
                <DayChart
                  title="Tokens by day"
                  data={usage.days}
                  series={[
                    { key: 'prompt_tokens', label: 'Input', fill: 'var(--chart-1)' },
                    { key: 'completion_tokens', label: 'Output', fill: 'var(--chart-2)' },
                  ]}
                />
              </div>
              {usage.last_30_days.cost_usd !== null && (
                <DayChart
                  title="Estimated cost by day"
                  data={usage.days}
                  series={[{ key: 'cost_usd', label: 'Estimated cost', fill: 'var(--chart-1)' }]}
                  tick={(n) => '$' + n}
                  value={(_, row) => costText(row)}
                />
              )}
            </>
          ) : (
            <p className="text-muted-foreground">No requests in the last 30 days.</p>
          )}

          <details>
            <summary className="min-h-11 cursor-pointer content-center font-medium">Show the numbers</summary>
            <div className="mt-4 space-y-4">
              <Card>
                <CardContent className="space-y-3">
                  <h2 className="text-base font-semibold">Today and last 30 days</h2>
                  <UsageTable
                    regionLabel="Totals"
                    firstHead="Period"
                    rows={[
                      ['Today', usage.today],
                      ['Last 30 days', usage.last_30_days],
                    ]}
                  />
                </CardContent>
              </Card>

              {days.length > 0 && (
                <Card>
                  <CardContent className="space-y-3">
                    <h2 className="text-base font-semibold">Last 30 days by day</h2>
                    <UsageTable
                      regionLabel="Requests by day"
                      firstHead="Date"
                      rows={days.map((d) => [d.date, d])}
                    />
                  </CardContent>
                </Card>
              )}
            </div>
          </details>

          <p className="text-sm text-muted-foreground">Estimated at list prices. On a free plan you pay nothing.</p>
        </>
      )}
    </>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="space-y-1">
        <p className="text-sm text-muted-foreground">{label}</p>
        <p className="text-2xl font-semibold">{value}</p>
      </CardContent>
    </Card>
  );
}

const BAR: Record<LimitLevel, string> = { normal: 'bg-chart-1', warning: 'bg-warning', danger: 'bg-destructive' };

function LimitCard({ remaining, limit, at }: { remaining: number; limit: number; at: string }) {
  const { used, level } = limitLevel(remaining, limit);
  const left = `${formatInt(remaining)} of ${formatInt(limit)}`;
  return (
    <Card>
      <CardContent className="space-y-3">
        <h2 className="text-base font-semibold">Request limit</h2>
        <p>{`${left} left today`}</p>
        <div
          role="meter"
          aria-label="Requests used today"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(used)}
          aria-valuetext={`${left} requests left`}
          className="h-3 overflow-hidden rounded-full bg-muted"
        >
          <div className={`h-full rounded-full ${BAR[level]}`} style={{ width: `${used}%` }} />
        </div>
        {level === 'warning' && <MessageText kind="warning">Running low</MessageText>}
        {level === 'danger' && <MessageText kind="failed">{remaining === 0 ? 'Used up' : 'Almost used up'}</MessageText>}
        <p className="text-sm text-muted-foreground">{`Reported by the provider on ${formatDate(at)}`}</p>
      </CardContent>
    </Card>
  );
}

function UsageTable({ regionLabel, firstHead, rows }: { regionLabel: string; firstHead: string; rows: [string, UsageRow][] }) {
  return (
    <div
      role="region"
      aria-label={regionLabel}
      tabIndex={0}
      className="relative w-full overflow-x-auto rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring"
    >
      <table className="w-full caption-bottom text-sm">
        <thead>
          <tr className="border-b">
            <th scope="col" className={HEAD}>
              {firstHead}
            </th>
            <th scope="col" className={HEAD_NUM}>
              Requests
            </th>
            <th scope="col" className={HEAD_NUM}>
              Input tokens
            </th>
            <th scope="col" className={HEAD_NUM}>
              Output tokens
            </th>
            <th scope="col" className={HEAD_NUM}>
              Estimated cost
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, row]) => (
            <tr key={label} className="border-b last:border-0">
              <th scope="row" className={`${CELL} text-left font-medium`}>
                {label}
              </th>
              <td className={CELL_NUM}>{formatInt(row.requests)}</td>
              <td className={CELL_NUM}>{formatInt(row.prompt_tokens)}</td>
              <td className={CELL_NUM}>{formatInt(row.completion_tokens)}</td>
              <td className={CELL_NUM}>{costText(row)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
