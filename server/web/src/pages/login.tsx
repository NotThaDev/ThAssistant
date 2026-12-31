import { useRef, useState, type FormEvent } from 'react';
import { AuthFrame } from '@/components/auth-frame';
import { Live, MessageText } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Field, FieldLabel } from '@/components/ui/field';
import { Input } from '@/components/ui/input';
import { errorText } from '@/lib/api';
import { unencrypted } from '@/lib/access';
import { signIn } from '@/lib/auth';
import type { Message } from '@/lib/message';

type LoginProps = { notice: string; onSignedIn: () => void };

export function LoginPage({ notice, onSignedIn }: LoginProps) {
  const passwordRef = useRef<HTMLInputElement>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<Message | null>(null);

  async function onSubmit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = ev.currentTarget; // React clears currentTarget after this handler returns
    const password = String(new FormData(form).get('password') ?? '');
    setSending(true);
    setError(null);
    try {
      await signIn(password);
      form.reset();
      onSignedIn();
    } catch (err) {
      setError(['failed', errorText(err)]);
      passwordRef.current?.focus();
    } finally {
      setSending(false);
    }
  }

  return (
    <AuthFrame>
      {unencrypted(window.location) && (
        <p>
          <MessageText kind="warning">Not encrypted: who controls this network can read the password.</MessageText>
        </p>
      )}
      <form method="post" action="/api/login" onSubmit={onSubmit} className="space-y-4">
        <Field>
          <FieldLabel htmlFor="login-password">Password</FieldLabel>
          <Input
            id="login-password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            ref={passwordRef}
          />
        </Field>
        <Button type="submit" className="w-full" disabled={sending}>
          Sign in
        </Button>
      </form>
      <Live message={notice ? ['info', notice] : null} />
      <Live message={error} role="alert" />
    </AuthFrame>
  );
}
