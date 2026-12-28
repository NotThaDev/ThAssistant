import { useCallback, useEffect, useRef, useState } from 'react';
import { LoadingButton } from '@/components/loading-button';
import { Live } from '@/components/message';
import { HistorySkeleton, Loading } from '@/components/skeletons';
import { TurnView } from '@/components/turn';
import { Card, CardContent } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { errorText } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { getDevices, getHistory, type Device, type Turn } from '@/lib/history';
import type { Message } from '@/lib/message';

const PAGE = 50;

export function HistoryPage() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [device, setDevice] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Message | null>(null);
  // Each request takes a number; only the newest one may write. Unmount bumps it too.
  const seq = useRef(0);

  const load = useCallback(async (id: string, before: number | null) => {
    const mine = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const data = await getHistory(id, PAGE, before);
      if (mine !== seq.current) return;
      setTurns((prev) => (before === null ? data.turns : [...prev, ...data.turns]));
      setNextBefore(data.next_before);
    } catch (err) {
      // Turns already shown stay: only the failed page is missing.
      if (mine === seq.current) setError(['failed', errorText(err)]);
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const mine = ++seq.current;
    getDevices().then(
      (list) => {
        if (mine !== seq.current) return;
        setDevices(list);
        const first = list[0]?.id;
        if (first) {
          setDevice(first);
          void load(first, null);
        } else {
          setLoading(false);
        }
      },
      (err: unknown) => {
        if (mine !== seq.current) return;
        setError(['failed', errorText(err)]);
        setLoading(false);
      },
    );
    return () => {
      seq.current++;
    };
  }, [load]);

  function pickDevice(id: string) {
    setDevice(id);
    setTurns([]);
    setNextBefore(null);
    void load(id, null);
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">History</h1>
        {devices.length > 1 && (
          <div className="flex w-full min-w-0 items-center gap-2 sm:w-auto">
            <Label htmlFor="history-device">Device</Label>
            <NativeSelect
              id="history-device"
              className="min-w-0 flex-1 sm:flex-none"
              value={device}
              onChange={(e) => pickDevice(e.target.value)}
            >
              {devices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.id + (d.last_seen ? ' · last seen ' + formatDate(d.last_seen) : '')}
                </option>
              ))}
            </NativeSelect>
          </div>
        )}
      </div>
      <Live message={error} />

      <Loading active={loading && turns.length === 0}>
        <HistorySkeleton />
      </Loading>
      {!loading && !error && turns.length === 0 && <p className="text-muted-foreground">No conversations yet.</p>}

      {turns.length > 0 && (
        <div className="space-y-4">
          {turns.map((turn) => (
            <Card key={turn.id} className="min-w-0">
              <CardContent>
                <TurnView turn={turn} />
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {nextBefore !== null && (
        <div>
          <LoadingButton variant="outline" loading={loading} loadingLabel="Loading older turns" onClick={() => void load(device, nextBefore)}>
            Load older
          </LoadingButton>
        </div>
      )}
    </>
  );
}
