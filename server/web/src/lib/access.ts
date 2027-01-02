import { api } from './api.ts';
import type { Kind } from './message.ts';

export type AccessMode = 'local' | 'cloudflare';
export type Here = 'local' | 'network' | 'https';

export interface Access {
  mode: AccessMode;
  network: boolean | null; // null = not chosen yet, closed
  domain: string;
  has_token: boolean;
  state: 'idle' | 'working' | 'failed' | 'setup_failed'; // failed: a renewal; setup_failed: a new domain, the rest still works
  error: string | null;
  expires: string | null; // ISO date
  url: string | null;
  network_port: number;
  password_ok: boolean;
  here: Here;
}

export type SaveAccess = { mode: 'local'; network: boolean } | { mode: 'cloudflare'; domain: string; token: string };

// Other pages listen to this to reload the access state after a change made elsewhere.
export const ACCESS_CHANGED = 'tha:access-changed';

export function getAccess() {
  return api.get<Access>('/access');
}

export function saveAccess(body: SaveAccess) {
  return api.put<Access>('/access', body);
}

export function notifyAccessChanged() {
  window.dispatchEvent(new Event(ACCESS_CHANGED));
}

// Plain http outside this computer: anything typed here travels in clear text.
export function unencrypted(location: { protocol: string; hostname: string }): boolean {
  return location.protocol === 'http:' && !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
}

function longDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
}

export function summary(a: Access): { kind: Kind; title: string; text: string } {
  // A renewal with a valid certificate changes nothing for the user.
  if (a.state === 'working' && !a.expires) {
    return { kind: 'info', title: 'Getting the certificate', text: 'It can take a few minutes. Until then nothing changes.' };
  }
  if (!a.password_ok && (a.mode === 'cloudflare' || a.network)) {
    return { kind: 'warning', title: 'Closed to the network: the password is too short', text: 'Only this computer can open this page.' };
  }
  if (a.mode === 'local') {
    if (a.network === null) {
      return { kind: 'info', title: 'Only this computer, for now', text: 'Choose below if other devices at home can open this page.' };
    }
    if (a.network) {
      return {
        kind: 'warning',
        title: 'Home network, not encrypted',
        text: `Every device on your network can open this page with the password, at http://<address of this computer>:${a.network_port}`,
      };
    }
    return { kind: 'ok', title: 'Only this computer', text: 'No other device can open this page.' };
  }
  if (a.state === 'failed') {
    if (a.expires) {
      return { kind: 'failed', title: 'The certificate was not renewed', text: `It works until ${longDate(a.expires)}.` };
    }
    return {
      kind: 'failed',
      title: 'The certificate was not renewed',
      text: 'HTTPS does not work now. Use http://localhost:8000 on this computer.',
    };
  }
  if (a.expires) {
    return {
      kind: 'ok',
      title: 'Home network, encrypted',
      text: `Every device on your network can open this page with the password. Certificate valid until ${longDate(a.expires)}.`,
    };
  }
  return { kind: 'info', title: 'HTTPS is not on yet', text: 'Turn it on below.' };
}
