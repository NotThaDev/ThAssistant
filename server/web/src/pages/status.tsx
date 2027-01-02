import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { LiveBadge } from '@/components/live-badge';
import { MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { Sparkline } from '@/components/sparkline';
import { Loading, StatusSkeleton } from '@/components/skeletons';
import { buttonVariants } from '@/components/ui/button';
import {
  batteryKind,
  chargeText,
  formatDate,
  KEY_TEXT,
  kbText,
  memoryKind,
  resetText,
  STATE_TEXT,
  temperatureKind,
  uptimeText,
  wifiKind,
  wifiText,
  type Level,
} from '@/lib/format';
import { useLiveStatus, type LastReport, type LiveBoard, type Sample } from '@/lib/live-status';
import type { Message } from '@/lib/message';
import type { Status } from '@/lib/status';
import { cn } from '@/lib/utils';

export function StatusPage() {
  const { data, connection } = useLiveStatus();
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Status</h1>
        <LiveBadge connection={connection} />
      </div>
      <Loading active={data === null}>
        <StatusSkeleton />
      </Loading>
      {data && (
        <div className={cn('space-y-6', connection === 'reconnecting' && 'opacity-60')}>
          <Today status={data.status} />
          <Boards boards={data.boards} />
        </div>
      )}
    </>
  );
}

function Today({ status }: { status: Status }) {
  const db: Message = status.db === 'ok' ? ['ok', 'Connected'] : ['failed', 'Not reachable'];
  const key: Message = status.key_source ? KEY_TEXT[status.key_source] : ['info', 'Unknown'];
  const last: Message = status.last_answer_at
    ? ['info', formatDate(status.last_answer_at)]
    : ['info', status.db === 'ok' ? 'No answers yet' : 'Unknown'];
  // Without a key Tha cannot answer: the fix is one click away.
  const keyHint =
    status.key_source === 'none'
      ? 'Tha cannot answer until you add one.'
      : status.key_source === 'unreadable'
        ? 'SECRET_KEY changed. Enter the key again.'
        : '';

  return (
    <dl className="grid gap-4 md:grid-cols-3">
      <Tile label="Database" value={msgValue(db)} />
      <Tile label="API key" value={msgValue(key)}>
        {keyHint && (
          <>
            <p className="text-sm text-muted-foreground">{keyHint}</p>
            <Link to="/settings" className={cn(buttonVariants({ variant: 'outline' }), 'mt-1 w-full')}>
              Open settings
            </Link>
          </>
        )}
      </Tile>
      <Tile label="Latest answer" value={msgValue(last)} />
    </dl>
  );
}

function Boards({ boards }: { boards: LiveBoard[] | null }) {
  if (boards === null)
    return (
      <div className="rounded-xl border border-border bg-card p-4">
        <MessageText kind="failed">The database is not reachable, so the boards cannot be shown.</MessageText>
      </div>
    );
  if (boards.length === 0)
    return (
      <div className="space-y-3 rounded-xl border border-border bg-card p-4">
        <p>No board paired yet.</p>
        <Link to="/settings" className={cn(buttonVariants({ variant: 'outline' }), 'w-fit')}>
          Pair a board in Settings
        </Link>
      </div>
    );
  return (
    <>
      {boards.map((board) => (
        <BoardStatus key={board.id} board={board} />
      ))}
    </>
  );
}

function BoardStatus({ board }: { board: LiveBoard }) {
  const { live, last } = board;
  const shown = live ?? last; // an offline board keeps its last report, marked as old
  const newest = board.samples.length > 0 ? Math.max(...board.samples.map((s) => s[0])) : null;
  return (
    <section className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <h2 className="text-lg font-semibold">Board</h2>
          <p className="break-all text-sm text-muted-foreground">{board.id}</p>
          <MessageText kind={live ? 'ok' : 'failed'} className="text-sm">
            {live ? 'Online · ' + STATE_TEXT[live.state] : 'Offline'}
          </MessageText>
        </div>
        <Link to="/board" className={cn(buttonVariants({ variant: 'outline' }), 'shrink-0')}>
          Open Board
        </Link>
      </div>

      {shown ? (
        <>
          {!live && (
            <p className="text-muted-foreground">
              Not connected.
              {newest !== null && ' Last data: ' + formatDate(new Date(newest * 1000).toISOString())}
            </p>
          )}
          <div className={cn(!live && 'opacity-60')}>
            <BoardTiles board={board} live={shown} />
          </div>
        </>
      ) : (
        <p className="text-muted-foreground">The board is not connected. Check that it is on.</p>
      )}

      <div className="rounded-xl border border-border bg-card p-4">
        <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
          {shown && (
            <>
              <Detail label="Network" value={live?.ssid || '—'} />
              <Detail label="Address" value={live?.ip || '—'} />
              <Detail label="Uptime" value={uptimeText(shown.uptime)} />
              <Detail label="Last restart" value={msgValue(resetText(shown.reset_reason))} />
              <Detail label="Firmware" value={shown.firmware || '—'} />
            </>
          )}
          <Detail label="Last connection" value={board.last_seen ? formatDate(board.last_seen) : 'Never'} />
        </dl>
      </div>
    </section>
  );
}

function BoardTiles({ board, live }: { board: LiveBoard; live: LastReport }) {
  const { battery, charging, usb, heap_free, heap_min, heap_total, power, power_max, rssi, temperature } = live;
  const level = battery === null ? undefined : batteryKind(battery);
  const wifiLevel = rssi === null ? undefined : wifiKind(rssi);
  const tempLevel = temperature === null ? undefined : temperatureKind(temperature);
  const memLevel = heap_free === null ? undefined : memoryKind(heap_free);
  const used = heap_free !== null && heap_total ? 1 - heap_free / heap_total : null;
  const usedPercent = used === null ? 0 : Math.round(used * 100);

  return (
    <dl className="grid gap-4 md:grid-cols-3">
      <Tile label="Battery" value={<BigValue level={level}>{battery === null ? '—' : battery + '%'}</BigValue>}>
        {battery !== null && level && (
          <Meter label="Battery" value={battery} min={0} max={100} text={battery + '%'} kind={level} />
        )}
        {chargeText(usb, charging) && <p className="text-sm text-muted-foreground">{chargeText(usb, charging)}</p>}
      </Tile>

      <Tile label="Power" value={<BigValue>{'~' + power.toFixed(1) + ' W'}</BigValue>}>
        <Meter
          label="Power"
          value={power}
          min={0}
          max={power_max}
          text={power.toFixed(1) + ' W of ' + power_max.toFixed(1) + ' W'}
        />
        <p className="text-sm text-muted-foreground">Estimated from the brightness</p>
      </Tile>

      <Tile label="Memory" value={<BigValue level={memLevel}>{heap_free === null ? '—' : kbText(heap_free) + ' free'}</BigValue>}>
        {used !== null && (
          <Meter label="Memory used" value={usedPercent} min={0} max={100} text={usedPercent + '% used'} kind={memLevel} />
        )}
        {heap_min !== null && <p className="text-sm text-muted-foreground">Lowest {kbText(heap_min)}</p>}
      </Tile>

      <Tile label="Wi-Fi signal" value={<BigValue level={wifiLevel}>{wifiText(rssi)}</BigValue>}>
        <Sparkline
          label="Wi-Fi signal over the last 5 minutes"
          samples={series(board.samples, 1)}
          minRange={20}
          format={(v) => v + ' dBm'}
          kind={wifiLevel}
        />
      </Tile>

      <Tile
        label="Chip temperature"
        value={<BigValue level={tempLevel}>{temperature === null ? '—' : Math.round(temperature) + ' °C'}</BigValue>}
      >
        <Sparkline
          label="Chip temperature over the last 5 minutes"
          samples={series(board.samples, 2)}
          minRange={10}
          format={(v) => Math.round(v) + ' °C'}
          kind={tempLevel}
        />
      </Tile>

      <Tile label="Free memory" value={<BigValue level={memLevel}>{kbText(heap_free)}</BigValue>}>
        <Sparkline
          label="Free memory over the last 5 minutes"
          samples={series(board.samples, 3)}
          minRange={20 * 1024}
          format={kbText}
          kind={memLevel}
        />
      </Tile>
    </dl>
  );
}

// Keeps the sample time and one value column (1 = rssi, 2 = temperature, 3 = heap free).
function series(samples: Sample[], column: 1 | 2 | 3): [number, number | null][] {
  return samples.map((s): [number, number | null] => [s[0], s[column]]);
}

function msgValue([kind, text]: Message) {
  return (
    <MessageText kind={kind} className="font-medium">
      {text}
    </MessageText>
  );
}

// The icon shows only for a warning or a failure, so colour is never the only signal.
function BigValue({ level, children }: { level?: Level; children: ReactNode }) {
  const className = 'flex break-words text-2xl font-semibold'; // flex: the same height with and without the icon
  if (level === 'ok') return <span className={cn(className, 'text-success')}>{children}</span>;
  return (
    <MessageText kind={level ?? ''} className={className}>
      {children}
    </MessageText>
  );
}

function Tile({ label, value, children }: { label: string; value: ReactNode; children?: ReactNode }) {
  return (
    <div className="space-y-2 rounded-xl border border-border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="space-y-2">
        {value}
        {children}
      </dd>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="break-words font-medium">{value}</dd>
    </div>
  );
}
