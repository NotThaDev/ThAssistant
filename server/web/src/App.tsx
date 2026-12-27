import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Outlet, useOutletContext } from 'react-router';
import { Nav } from '@/components/nav';
import { Live, MessageText } from '@/components/message';
import { Snackbar, useSnackbar } from '@/components/snackbar';
import { Button, buttonVariants } from '@/components/ui/button';
import { ApiFailure, errorText, onSessionExpired } from '@/lib/api';
import { signOut } from '@/lib/auth';
import type { Kind, Message } from '@/lib/message';
import { getStatus, type Status } from '@/lib/status';
import { cn } from '@/lib/utils';
import { LoginPage } from '@/pages/login';

export type AppContext = {
  status: Status | null;
  refreshStatus: () => Promise<void>;
  snack: (text: string) => void;
};

export function useApp() {
  return useOutletContext<AppContext>();
}

type View = 'loading' | 'error' | 'login' | 'app';
type Banner = { kind: Kind; text: string; action: boolean };

let loadedAt = 0;

// The status page skips its own request right after the app loaded the status.
export function statusIsFresh() {
  return Date.now() - loadedAt < 1000;
}

function bannersFor(status: Status | null): Banner[] {
  const items: Banner[] = [];
  if (status) {
    if (status.key_source === 'none') {
      items.push({ kind: 'warning', text: 'No API key. Tha cannot answer until you add one.', action: true });
    } else if (status.key_source === 'unreadable') {
      items.push({ kind: 'failed', text: 'The saved API key cannot be read, because SECRET_KEY changed. Enter the key again.', action: true });
    }
    if (status.db === 'error') items.push({ kind: 'failed', text: 'The database is not reachable.', action: false });
  }
  return items;
}

export function App() {
  const [view, setView] = useState<View>('loading');
  const [status, setStatus] = useState<Status | null>(null);
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [alert, setAlert] = useState<Message | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const { text: snackText, snack } = useSnackbar();
  const viewRef = useRef(view);
  const ticket = useRef(0);

  useEffect(() => {
    viewRef.current = view;
  }, [view]);

  useEffect(() => {
    onSessionExpired(() => {
      if (viewRef.current !== 'app') return;
      setNotice('Session expired. Sign in again.');
      setView('login');
    });
  }, []);

  const start = useCallback(() => {
    const current = ++ticket.current;
    setView('loading');
    getStatus().then(
      (next) => {
        if (current !== ticket.current) return;
        loadedAt = Date.now();
        setStatus(next);
        setNotice('');
        setAlert(null);
        setView('app');
      },
      (err: unknown) => {
        if (current !== ticket.current) return;
        if (err instanceof ApiFailure && err.status === 401) {
          setView('login');
          return;
        }
        setLoadError(errorText(err));
        setView('error');
      },
    );
  }, []);

  useEffect(() => {
    start();
  }, [start]);

  const refreshStatus = useCallback(async () => {
    const current = ++ticket.current;
    const next = await getStatus();
    if (current === ticket.current) setStatus(next);
  }, []);

  async function onSignOut() {
    setSigningOut(true);
    setAlert(null);
    try {
      await signOut();
      location.reload(); // drops the data still in the page
    } catch (err) {
      setAlert(['failed', errorText(err)]);
      setSigningOut(false);
    }
  }

  if (view === 'loading') return <p role="status" className="flex min-h-dvh items-center justify-center p-4 text-muted-foreground">Loading...</p>;

  if (view === 'error') {
    return (
      <div role="alert" className="flex min-h-dvh flex-col items-center justify-center gap-4 p-4">
        <MessageText kind="failed">{loadError}</MessageText>
        <Button variant="outline" onClick={start}>Try again</Button>
      </div>
    );
  }

  if (view === 'login') return <LoginPage notice={notice} onSignedIn={start} />;

  const context: AppContext = { status, refreshStatus, snack };

  return (
    <>
      <Nav onSignOut={onSignOut} signingOut={signingOut} />
      <main className="min-h-dvh pt-14 md:pt-0 md:pl-56">
        <div className="mx-auto max-w-3xl space-y-4 p-4 pb-28 md:p-8">
          <div role="region" aria-label="Warnings" className="space-y-2">
            {bannersFor(status).map((b) => (
              <div key={b.text} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card p-3 text-sm">
                <MessageText kind={b.kind}>{b.text}</MessageText>
                {b.action && (
                  <Link to="/settings" className={cn(buttonVariants({ variant: 'outline', size: 'sm' }))}>
                    Open settings
                  </Link>
                )}
              </div>
            ))}
          </div>
          <Live message={alert} role="alert" />
          <Outlet context={context} />
        </div>
      </main>
      <Snackbar text={snackText} />
    </>
  );
}
