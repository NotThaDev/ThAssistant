import { useCallback, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useOutletContext } from 'react-router';
import { Nav } from '@/components/nav';
import { Live, MessageText } from '@/components/message';
import { AppFrame, Loading } from '@/components/skeletons';
import { Snackbar, useSnackbar } from '@/components/snackbar';
import { Button } from '@/components/ui/button';
import { ApiFailure, errorText, onSessionExpired } from '@/lib/api';
import { signOut } from '@/lib/auth';
import type { Message } from '@/lib/message';
import { getStatus, type Status } from '@/lib/status';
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

let loadedAt = 0;

// The status page skips its own request right after the app loaded the status.
export function statusIsFresh() {
  return Date.now() - loadedAt < 1000;
}

export function App() {
  const [view, setView] = useState<View>('loading');
  const [status, setStatus] = useState<Status | null>(null);
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [alert, setAlert] = useState<Message | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const { text: snackText, snack, dismiss: dismissSnack } = useSnackbar();
  const viewRef = useRef(view);
  const { pathname } = useLocation();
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

  useEffect(() => {
    setAlert(null); // a failed sign-out is old news on another page
  }, [pathname]);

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

  if (view === 'loading')
    return (
      <Loading active>
        <AppFrame />
      </Loading>
    );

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
        <div className="mx-auto max-w-screen-2xl space-y-4 p-4 pb-28 md:p-6">
          <Live message={alert} role="alert" />
          <Outlet context={context} />
        </div>
      </main>
      <Snackbar text={snackText} onDismiss={dismissSnack} />
    </>
  );
}
