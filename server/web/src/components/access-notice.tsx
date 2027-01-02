import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { Live, MessageText } from '@/components/message';
import { Button } from '@/components/ui/button';
import { ACCESS_CHANGED, getAccess, notifyAccessChanged, saveAccess, unencrypted, type Access } from '@/lib/access';
import { errorText } from '@/lib/api';
import type { Message } from '@/lib/message';

// On every page: warns when this page is plain http, and asks once whether other devices may open it.
export function AccessNotice() {
  const [access, setAccess] = useState<Access | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Message | null>(null);

  const load = useCallback(() => {
    getAccess().then(setAccess, () => {}); // the notice is optional: a failed read shows nothing
  }, []);

  useEffect(() => {
    load();
    window.addEventListener(ACCESS_CHANGED, load);
    return () => window.removeEventListener(ACCESS_CHANGED, load);
  }, [load]);

  async function choose(network: boolean) {
    setBusy(true);
    setError(null);
    try {
      setAccess(await saveAccess({ mode: 'local', network }));
      notifyAccessChanged();
    } catch (err) {
      setError(['failed', errorText(err)]);
    } finally {
      setBusy(false);
    }
  }

  const insecure = unencrypted(window.location);
  const askChoice = access?.mode === 'local' && access.network === null;
  if (!insecure && !askChoice) return null;

  return (
    <div className="space-y-3">
      {insecure && (
        <p>
          <MessageText kind="warning">Not encrypted: do not type an API key here.</MessageText>{' '}
          <Link to="/settings#access" className="underline underline-offset-4">
            Who can open this page
          </Link>
        </p>
      )}
      {askChoice && (
        <div className="space-y-3 rounded-xl border border-border bg-card p-4">
          <MessageText kind="info">Other devices at home can open this page too, not encrypted, if you want.</MessageText>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => void choose(true)}>
              Make it visible
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => void choose(false)}>
              Only this computer
            </Button>
          </div>
          <Live message={error} role="alert" />
        </div>
      )}
    </div>
  );
}
