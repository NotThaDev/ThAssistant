import { useEffect, useState } from 'react';
import type { BoardLive } from './boards.ts';
import { getStatus, type Status } from './status.ts';

// [time (unix s), rssi, temperature, heapFree]
export type Sample = [time: number, rssi: number | null, temperature: number | null, heapFree: number | null];

export type LiveReport = BoardLive & { power: number; power_max: number };
export type LastReport = Omit<LiveReport, 'awake' | 'ssid' | 'ip'>;

export interface LiveBoard {
  id: string;
  created_at: string;
  last_seen: string | null;
  live: LiveReport | null; // null = not connected
  last: LastReport | null; // last known report while not connected; null when connected or never sent one
  samples: Sample[]; // last 5 minutes
}

export interface LiveStatus {
  status: Status;
  boards: LiveBoard[] | null; // null = the database does not answer
}

export type Connection = 'connecting' | 'live' | 'reconnecting';

export interface LiveState {
  data: LiveStatus | null;
  connection: Connection;
}

const STREAM_URL = '/api/status/stream';
const RETRY_MS = 5000;
const SILENCE_MS = 15000; // events come every second, or after about 10 when the database is down

// The stream runs only while the tab is visible: a hidden tab needs no updates.
export function useLiveStatus(): LiveState {
  const [data, setData] = useState<LiveStatus | null>(null);
  const [connection, setConnection] = useState<Connection>('connecting');

  useEffect(() => {
    let active = true;
    let source: EventSource | null = null;
    let timer = 0;
    let silence = 0;
    let received = false;

    // Before the first event, a reconnect is still the first connection.
    const pending = (): Connection => (received ? 'reconnecting' : 'connecting');

    function stop() {
      source?.close();
      source = null;
      clearTimeout(timer);
      timer = 0;
      clearTimeout(silence);
    }

    // A connection can die without an error, for example when the computer sleeps: the badge must not stay Live.
    function watchSilence() {
      clearTimeout(silence);
      silence = window.setTimeout(() => {
        stop();
        start();
      }, SILENCE_MS);
    }

    function start() {
      if (!active || source || document.hidden) return;
      setConnection(pending());
      const es = new EventSource(STREAM_URL);
      source = es;
      watchSilence();
      es.onmessage = (event: MessageEvent<string>) => {
        if (!active || source !== es) return;
        let next: LiveStatus;
        try {
          next = JSON.parse(event.data) as LiveStatus;
        } catch {
          return; // a broken event is skipped, the next one carries the whole state
        }
        received = true;
        watchSilence();
        setData(next);
        setConnection('live');
      };
      es.onerror = () => {
        if (!active || source !== es) return;
        setConnection(pending());
        if (es.readyState !== EventSource.CLOSED) return; // the browser retries by itself
        // The browser gives up (for example the session expired): check the session, then try again.
        stop();
        void getStatus().catch(() => {}); // a 401 sends the user to sign-in
        timer = window.setTimeout(() => {
          timer = 0;
          start();
        }, RETRY_MS);
      };
    }

    function onVisibility() {
      if (document.hidden) {
        stop();
        setConnection(pending());
      } else {
        start();
      }
    }

    start();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      active = false;
      stop();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);

  return { data, connection };
}
