import type { ComponentProps } from 'react';
import { Bar, BarChart, CartesianGrid, ReferenceLine, XAxis, YAxis } from 'recharts';
import { Card, CardContent } from '@/components/ui/card';
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart';
import { limitFits } from '@/lib/chart';
import { compactInt, formatDay, formatInt } from '@/lib/format';
import type { Usage, UsageRow } from '@/lib/usage';

interface Series {
  key: 'requests' | 'prompt_tokens' | 'completion_tokens' | 'cost_usd';
  label: string;
  fill: string;
}

interface DayChartProps {
  title: string;
  data: Usage['days'];
  series: Series[];
  tick?: (n: number) => string;
  value?: (n: number, row: UsageRow) => string;
  limit?: number | null;
}

// Recharts' default gray is too dark on the dark theme.
const AXIS_TEXT = { fill: 'var(--muted-foreground)' };

export function DayChart({ title, data, series, tick = compactInt, value = formatInt, limit }: DayChartProps) {
  const config: ChartConfig = Object.fromEntries(series.map((s) => [s.key, { label: s.label }]));
  const multi = series.length > 1;
  const highest = Math.max(0, ...data.map((d) => Number(d[series[0].key]) || 0));
  const fits = limit != null && limitFits(limit, highest);

  return (
    <Card>
      <CardContent className="space-y-3">
        <h2 className="text-base font-semibold">{title}</h2>
        <ChartContainer config={config} className="aspect-auto h-56 w-full rounded-md has-focus-visible:ring-3 has-focus-visible:ring-ring">
          <BarChart data={data} title={title} margin={{ top: 16, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="date" tick={AXIS_TEXT} tickFormatter={formatDay} tickLine={false} axisLine={false} minTickGap={24} />
            <YAxis width={56} tick={AXIS_TEXT} tickFormatter={tick} tickLine={false} axisLine={false} allowDecimals={series[0].key === 'cost_usd'} />
            <ChartTooltip isAnimationActive={false} filterNull={false} content={<DayTooltip series={series} value={value} />} />
            {multi && <ChartLegend itemSorter={null} content={<ChartLegendContent />} />}
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                name={s.key}
                fill={s.fill}
                stackId="a"
                maxBarSize={24}
                stroke={multi ? 'var(--card)' : undefined}
                strokeWidth={multi ? 2 : undefined}
                radius={i === series.length - 1 ? [4, 4, 0, 0] : undefined}
                isAnimationActive={false}
              />
            ))}
            {fits && (
              <ReferenceLine
                y={limit}
                ifOverflow="extendDomain"
                stroke="var(--muted-foreground)"
                strokeDasharray="6 4"
                strokeWidth={1.5}
                label={{ value: `Limit ${formatInt(limit)}`, position: 'insideTopRight', fill: 'var(--muted-foreground)' }}
              />
            )}
          </BarChart>
        </ChartContainer>
        {limit != null && !fits && <p className="text-sm text-muted-foreground">{`Limit ${formatInt(limit)} a day, above this scale`}</p>}
      </CardContent>
    </Card>
  );
}

// Screen readers announce the hovered or focused day; the box exists before the first hover.
function DayTooltip({ series, value, ...props }: ComponentProps<typeof ChartTooltipContent> & Required<Pick<DayChartProps, 'series' | 'value'>>) {
  return (
    <div role="status" aria-live="assertive">
      <ChartTooltipContent
        {...props}
        labelFormatter={(_, payload) => formatDay(payload[0].payload.date)}
        formatter={(v, name, item) => (
          <>
            <div className="size-2.5 shrink-0 rounded-[2px]" style={{ backgroundColor: item.color }} />
            <div className="flex flex-1 justify-between gap-2 leading-none">
              <span className="text-muted-foreground">{series.find((s) => s.key === name)?.label}</span>
              <span className="font-medium tabular-nums">{value(Number(v ?? 0), item.payload as UsageRow)}</span>
            </div>
          </>
        )}
      />
    </div>
  );
}
