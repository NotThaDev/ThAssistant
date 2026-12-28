import { useEffect, useState } from 'react';
import { Live } from '@/components/message';
import { Loading, UsageSkeleton } from '@/components/skeletons';
import { Card, CardContent } from '@/components/ui/card';
import { errorText } from '@/lib/api';
import { costText, formatInt } from '@/lib/format';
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
          {usage.remaining_requests !== null && <p>{`Requests left today: ${usage.remaining_requests}`}</p>}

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

          {days.length > 0 ? (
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
          ) : (
            <p className="text-muted-foreground">No requests in the last 30 days.</p>
          )}

          <p className="text-sm text-muted-foreground">Estimated at list prices. On a free plan you pay nothing.</p>
        </>
      )}
    </>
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
