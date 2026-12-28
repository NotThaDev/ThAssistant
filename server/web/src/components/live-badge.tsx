import { TriangleAlert } from 'lucide-react';
import type { Connection } from '@/lib/live-status';
import { cn } from '@/lib/utils';

const LABEL: Record<Connection, string> = { connecting: 'Connecting', live: 'Live', reconnecting: 'Reconnecting' };

// Always mounted, and its text changes only with the connection, so it is not read out every second.
export function LiveBadge({ connection }: { connection: Connection }) {
  return (
    <span
      role="status"
      title="This page updates by itself"
      className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-sm font-medium"
    >
      {connection === 'reconnecting' ? (
        <TriangleAlert aria-hidden="true" className="size-4 text-warning" />
      ) : (
        <span
          aria-hidden="true"
          className={cn('size-2 rounded-full', connection === 'live' ? 'bg-success motion-safe:animate-pulse' : 'bg-muted-foreground')}
        />
      )}
      {LABEL[connection]}
    </span>
  );
}
