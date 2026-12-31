import { useCallback, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useOutletContext } from 'react-router';
import { AccessNotice } from '@/components/access-notice';
import { Nav } from '@/components/nav';
import { Live, MessageText } from '@/components/message';
import { AppFrame, Loading } from '@/components/skeletons';
import { Snackbar, useSnackbar } from '@/components/snackbar';
import { Button } from '@/components/ui/button';
import { ApiFailure, errorText, onSessionExpired } from '@/lib/api';
import { setupNeeded, signOut } from '@/lib/auth';
import type { Message } from '@/lib/message';
import { getStatus } from '@/lib/status';
import { LoginPage } from '@/pages/login';
import { SetupPage } from '@/pages/setup';

export type AppContext = {
  snack: (text: string) => void;
};

export function useApp() {
  return useOutletContext<AppContext>();
}

type View = 'loading' | 'error' | 'login' | 'setup' | 'app';

export function App() {
  const [view, setView] = useState<View>('loading');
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
      () => {
        if (current !== ticket.current) return;
        setNotice('');
        setAlert(null);
        setView('app');
      },
      (err: unknown) => {
        if (current !== ticket.current) return;
        if (err instanceof ApiFailure && err.status === 401) {
          setupNeeded().then(
            (needed) => {
              if (current !== ticket.current) return;
              setView(needed ? 'setup' : 'login');
            },
            (setupErr: unknown) => {
              if (current !== ticket.current) return;
              setLoadError(errorText(setupErr));
              setView('error');
            },
          );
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
  if (view === 'setup') return <SetupPage onSignedIn={start} />;

  const context: AppContext = { snack };

  return (
    <>
      <Nav onSignOut={onSignOut} signingOut={signingOut} />
      <main className="min-h-dvh pt-14 md:pt-0 md:pl-56">
        <div className="mx-auto max-w-screen-2xl space-y-4 p-4 pb-28 md:p-6">
          <AccessNotice />
          <Live message={alert} role="alert" />
          <Outlet context={context} />
        </div>
      </main>
      <Snackbar text={snackText} onDismiss={dismissSnack} />
    </>
  );
}
