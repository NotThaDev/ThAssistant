import { Fragment, useCallback, useEffect, useState } from 'react';
import { Live, MessageText } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { errorText } from '@/lib/api';
import { formatDate, KEY_TEXT } from '@/lib/format';
import type { Message } from '@/lib/message';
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
  const rows: [string, Message][] = [
    ['Database', db],
    ['API key', key],
    ['Latest answer', last],
  ];

  return (
    <>
      <h1 className="text-2xl font-semibold">Status</h1>
      <Card>
        <CardContent>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
            {rows.map(([label, [kind, text]]) => (
              <Fragment key={label}>
                <dt className="text-muted-foreground">{label}</dt>
                <dd>
                  <MessageText kind={kind}>{text}</MessageText>
                </dd>
              </Fragment>
            ))}
          </dl>
        </CardContent>
      </Card>
      <Button variant="outline" onClick={refresh} disabled={loading}>
        Refresh
      </Button>
      <Live message={message} />
    </>
  );
}
