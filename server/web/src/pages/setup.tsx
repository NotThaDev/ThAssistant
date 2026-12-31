import { useRef, useState, type FormEvent } from 'react';
import { AuthFrame } from '@/components/auth-frame';
import { Live } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Field, FieldDescription, FieldLabel } from '@/components/ui/field';
import { Input } from '@/components/ui/input';
import { errorText } from '@/lib/api';
import { choosePassword } from '@/lib/auth';
import type { Message } from '@/lib/message';

type SetupProps = { onSignedIn: () => void };

export function SetupPage({ onSignedIn }: SetupProps) {
  const repeatRef = useRef<HTMLInputElement>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<Message | null>(null);

  async function onSubmit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = ev.currentTarget; // React clears currentTarget after this handler returns
    const data = new FormData(form);
    const password = String(data.get('password') ?? '');
    if (password !== String(data.get('repeat') ?? '')) {
      setError(['failed', 'The two passwords are not the same.']);
      repeatRef.current?.focus();
      return;
    }
    setSending(true);
    setError(null);
    try {
      await choosePassword(password);
      form.reset();
      onSignedIn();
    } catch (err) {
      setError(['failed', errorText(err)]);
    } finally {
      setSending(false);
    }
  }

  return (
    <AuthFrame>
      <p className="text-sm text-muted-foreground">Choose the password for this page. You need it to sign in.</p>
      <form onSubmit={onSubmit} className="space-y-4">
        <Field>
          <FieldLabel htmlFor="setup-password">Password</FieldLabel>
          <Input
            id="setup-password"
            name="password"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            maxLength={200}
            aria-describedby="setup-password-hint"
          />
          <FieldDescription id="setup-password-hint">At least 8 characters.</FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="setup-repeat">Repeat password</FieldLabel>
          <Input
            id="setup-repeat"
            name="repeat"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            maxLength={200}
            ref={repeatRef}
          />
        </Field>
        <Button type="submit" className="w-full" disabled={sending}>
          Save password
        </Button>
      </form>
      <Live message={error} role="alert" />
    </AuthFrame>
  );
}
