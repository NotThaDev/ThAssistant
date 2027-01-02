import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ConfirmDialog } from '@/components/confirm';
import { LoadingButton } from '@/components/loading-button';
import { Live, MessageText } from '@/components/message';
import { Loading } from '@/components/skeletons';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { ACCESS_CHANGED, getAccess, notifyAccessChanged, saveAccess, summary, type Access, type AccessMode } from '@/lib/access';
import { MESSAGES, errorText } from '@/lib/api';
import type { Kind, Message } from '@/lib/message';
import { cn } from '@/lib/utils';
import { Section } from './section';

const BOX: Record<Kind, string> = { ok: 'border-success', warning: 'border-warning', failed: 'border-destructive', info: 'border-border' };
const CARD = 'rounded-xl border p-4 transition-colors';

// Who can open the page: the local/network switch and the HTTPS setup with Cloudflare.
export function AccessSection() {
  const [access, setAccess] = useState<Access | null>(null); // null = first answer not here yet
  const [loadError, setLoadError] = useState('');
  const [picked, setPicked] = useState<AccessMode>('local');
  const [network, setNetwork] = useState(false);
  const [domain, setDomain] = useState('');
  const [token, setToken] = useState('');
  const [saving, setSaving] = useState<AccessMode | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [announce, setAnnounce] = useState<Message | null>(null);
  const [confirm, setConfirm] = useState<'close-network' | 'turn-off-https' | null>(null);
  const seq = useRef(0); // only the newest answer may write
  const wasWorking = useRef(false);

  // The draft (choice, switch, fields) starts again from the saved state, not on every poll.
  function reset(a: Access) {
    setPicked(a.mode);
    setNetwork(a.network === true);
    setDomain(a.domain);
    setToken('');
  }

  function apply(a: Access) {
    if (wasWorking.current && a.state !== 'working') {
      const s = summary(a);
      setAnnounce(a.state === 'setup_failed' ? ['failed', 'HTTPS was not turned on for this domain.'] : [s.kind, s.title]);
      if (a.state === 'idle') notifyAccessChanged(); // the notice at the top may have to go
    }
    wasWorking.current = a.state === 'working';
    setAccess(a);
  }

  const load = useCallback(async (resetDraft: boolean) => {
    const mine = ++seq.current;
    try {
      const a = await getAccess();
      if (mine !== seq.current) return;
      setLoadError('');
      apply(a);
      if (resetDraft) reset(a);
    } catch (err) {
      if (mine === seq.current) setLoadError(errorText(err));
    }
  }, []);

  useEffect(() => {
    void load(true);
    const onChanged = () => void load(true);
    window.addEventListener(ACCESS_CHANGED, onChanged);
    return () => {
      seq.current++;
      window.removeEventListener(ACCESS_CHANGED, onChanged);
    };
  }, [load]);

  const working = access?.state === 'working';
  useEffect(() => {
    if (!working) return;
    const timer = window.setInterval(() => void load(false), 3000);
    return () => window.clearInterval(timer);
  }, [working, load]);

  async function saveLocal(next: boolean) {
    setSaving('local');
    setMessage(null);
    try {
      const a = await saveAccess({ mode: 'local', network: next });
      apply(a);
      reset(a);
      notifyAccessChanged();
    } catch (err) {
      setMessage(['failed', errorText(err)]);
    } finally {
      setSaving(null);
    }
  }

  function onLocalSave() {
    if (!access) return;
    if (access.mode === 'cloudflare') return setConfirm('turn-off-https');
    if (access.here === 'network' && !network) return setConfirm('close-network');
    void saveLocal(network);
  }

  async function onHttpsSave(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving('cloudflare');
    setMessage(null);
    try {
      const a = await saveAccess({ mode: 'cloudflare', domain: domain.trim(), token: token.trim() });
      apply(a);
      setToken(''); // the rest of the form stays: the certificate can still fail
    } catch (err) {
      setMessage(['failed', errorText(err)]);
    } finally {
      setSaving(null);
    }
  }

  const heading = {
    title: 'Who can open this page',
    description: 'This computer always can, at http://localhost:8000.',
  };

  if (!access) {
    return (
      <div id="access" className="scroll-mt-20">
        <Section {...heading}>
          <Loading active={loadError === ''}>
            <Skeleton className="h-24 w-full" />
          </Loading>
          <Live message={loadError ? ['failed', loadError] : null} role="alert" />
        </Section>
      </div>
    );
  }

  const s = summary(access);
  const here = access.here;
  const frozen = here === 'network'; // the HTTPS form cannot be used over plain http on the home network
  const localDirty = access.mode !== 'local' || access.network !== network;

  return (
    <div id="access" className="scroll-mt-20">
      <Section {...heading}>
        <div className="space-y-2 rounded-xl border-2 bg-card p-4" role="region" aria-label="Current state">
          <div className={cn('space-y-1 border-l-4 pl-3', BOX[s.kind])}>
            <MessageText kind={s.kind} className="text-base font-semibold">
              {s.title}
            </MessageText>
            <p>
              {s.text}
              {access.url && (
                <>
                  {' '}
                  <a href={access.url} className="break-all underline underline-offset-4">
                    {access.url}
                  </a>
                </>
              )}
            </p>
          </div>
          {access.error && (
            <p>
              <MessageText kind="failed">{MESSAGES[access.error] ?? 'The certificate could not be obtained.'}</MessageText>
            </p>
          )}
        </div>

        {!access.password_ok && (
          <p>
            <MessageText kind="warning">{MESSAGES.short_password}</MessageText>
          </p>
        )}

        <fieldset className="space-y-3">
          <legend className="sr-only">How other devices open this page</legend>

          <div className={cn(CARD, picked === 'local' ? 'border-primary' : 'border-border')}>
            <label className="flex cursor-pointer items-start gap-3">
              <input
                type="radio"
                name="access-mode"
                value="local"
                checked={picked === 'local'}
                onChange={() => {
                  setPicked('local');
                  setMessage(null);
                }}
                className="mt-1 size-4 accent-primary"
              />
              <span>
                <span className="block font-medium">Local</span>
                <span className="block text-sm text-muted-foreground">Other devices use the address of this computer. Nothing to set up.</span>
              </span>
            </label>
            {picked === 'local' && (
              <div className="mt-4 space-y-4 md:pl-7">
                <div className="flex items-start gap-3">
                  <Switch
                    checked={network}
                    onCheckedChange={(checked) => setNetwork(checked)}
                    aria-labelledby="access-network-label"
                    aria-describedby="access-network-text"
                  />
                  <div className="space-y-1">
                    <p id="access-network-label" className="font-medium">
                      Visible on the home network
                    </p>
                    <p id="access-network-text" className="text-sm text-muted-foreground">
                      Phones and computers at home can open this page, with the password. The connection is <strong className="text-foreground">not encrypted</strong>: who controls your
                      network can read the password and the conversations.
                    </p>
                  </div>
                </div>
                <div className="flex justify-end">
                  <LoadingButton
                    type="button"
                    loading={saving === 'local'}
                    loadingLabel="Saving"
                    disabled={!localDirty || working}
                    onClick={onLocalSave}
                  >
                    Save
                  </LoadingButton>
                </div>
              </div>
            )}
          </div>

          <div className={cn(CARD, picked === 'cloudflare' ? 'border-primary' : 'border-border')}>
            <label className="flex cursor-pointer items-start gap-3">
              <input
                type="radio"
                name="access-mode"
                value="cloudflare"
                checked={picked === 'cloudflare'}
                onChange={() => {
                  setPicked('cloudflare');
                  setMessage(null);
                }}
                className="mt-1 size-4 accent-primary"
              />
              <span>
                <span className="block font-medium">Cloudflare</span>
                <span className="block text-sm text-muted-foreground">HTTPS with your own domain on Cloudflare. The connection is encrypted.</span>
              </span>
            </label>
            {picked === 'cloudflare' && (
              <div className="mt-4 space-y-4 md:pl-7">
                <ol className="list-decimal space-y-2 pl-5 text-sm">
                  <li>In Cloudflare, create an API token limited to this domain, with Zone: Read and DNS: Edit. Who has it can change every DNS record of the domain.</li>
                  <li>Add an A record with the address of this computer on your home network, and the proxy off (DNS only). Reserve that address in your router.</li>
                  <li>The name and this address become public: choose a name that says nothing private.</li>
                </ol>

                {frozen && (
                  <p>
                    <MessageText kind="warning">{MESSAGES.not_encrypted}</MessageText>
                  </p>
                )}

                <form noValidate onSubmit={onHttpsSave} className="space-y-4">
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="access-domain">Domain</Label>
                      <Input
                        id="access-domain"
                        value={domain}
                        disabled={frozen}
                        placeholder="tha.example.com"
                        autoComplete="off"
                        onChange={(e) => setDomain(e.target.value)}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="access-token">API token</Label>
                      <Input
                        id="access-token"
                        type="password"
                        autoComplete="off"
                        autoCapitalize="off"
                        spellCheck={false}
                        value={token}
                        disabled={frozen}
                        placeholder={access.has_token ? 'Saved' : ''}
                        onChange={(e) => setToken(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <p className="text-sm text-muted-foreground">
                      By turning it on you accept{' '}
                      <a href="https://letsencrypt.org/repository/" target="_blank" rel="noreferrer" className="underline underline-offset-4">
                        the terms of Let's Encrypt
                      </a>
                      .
                    </p>
                    <LoadingButton type="submit" loading={saving === 'cloudflare'} loadingLabel="Saving" disabled={frozen || working}>
                      Turn on HTTPS
                    </LoadingButton>
                  </div>
                </form>
              </div>
            )}
          </div>
        </fieldset>

        <Live message={announce} />
        <Live message={message} role="alert" />
      </Section>

      <ConfirmDialog
        open={confirm === 'close-network'}
        title="Close this page to the network?"
        description="This device loses the page at once. Open it again on the computer that runs Tha."
        confirmLabel="Close"
        onConfirm={() => {
          setConfirm(null);
          void saveLocal(network);
        }}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === 'turn-off-https'}
        title="Turn off HTTPS?"
        description={
          'The token and the certificate are deleted. A board installed with the https:// address stops working until its firmware is installed again.' +
          (here === 'https' ? ' This device loses the page at once.' : '')
        }
        confirmLabel="Turn off HTTPS"
        onConfirm={() => {
          setConfirm(null);
          void saveLocal(network);
        }}
        onCancel={() => setConfirm(null)}
      />
    </div>
  );
}
