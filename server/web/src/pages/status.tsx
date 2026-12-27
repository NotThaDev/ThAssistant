import { RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { Live, MessageText } from '@/components/message';
import { Button, buttonVariants } from '@/components/ui/button';
import { errorText } from '@/lib/api';
import { formatDate, KEY_TEXT } from '@/lib/format';
import type { Message } from '@/lib/message';
import { cn } from '@/lib/utils';
import { statusIsFresh, useApp } from '@/App';

export function StatusPage() {
  const { status, refreshStatus } = useApp();
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setMessage(null);
    try {
      await refreshStatus();
    } catch (err) {
      setMessage(['failed', errorText(err)]);
    } finally {
      setLoading(false);
    }
  }, [refreshStatus]);

  useEffect(() => {
    if (!statusIsFresh()) void refresh();
  }, [refresh]);

  const db: Message = !status ? ['info', 'Unknown'] : status.db === 'ok' ? ['ok', 'Connected'] : ['failed', 'Not reachable'];
  const key: Message = status?.key_source ? KEY_TEXT[status.key_source] : ['info', 'Unknown'];
  const last: Message = status?.last_answer_at
    ? ['info', formatDate(status.last_answer_at)]
    : ['info', status?.db === 'ok' ? 'No answers yet' : 'Unknown'];
  // Without a key Tha cannot answer: the fix is one click away.
  const keyHint =
    status?.key_source === 'none'
      ? 'Tha cannot answer until you add one.'
      : status?.key_source === 'unreadable'
        ? 'SECRET_KEY changed. Enter the key again.'
        : '';

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Status</h1>
        <Button variant="outline" onClick={refresh} disabled={loading}>
          <RefreshCw aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <Live message={message} />
      <dl className="grid gap-4 md:grid-cols-3">
        <Tile label="Database" value={db} />
        <Tile label="API key" value={key}>
          {keyHint && (
            <>
              <p className="text-sm text-muted-foreground">{keyHint}</p>
              <Link to="/settings" className={cn(buttonVariants({ variant: 'outline' }), 'mt-1 w-full')}>
                Open settings
              </Link>
            </>
          )}
        </Tile>
        <Tile label="Latest answer" value={last} />
      </dl>
    </>
  );
}

function Tile({ label, value: [kind, text], children }: { label: string; value: Message; children?: ReactNode }) {
  return (
    <div className="space-y-2 rounded-xl border border-border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="space-y-2">
        <MessageText kind={kind} className="font-medium">
          {text}
        </MessageText>
        {children}
      </dd>
    </div>
  );
}
