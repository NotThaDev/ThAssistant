import { MESSAGES } from './api.ts';
import type { BoardUpdate } from './boards.ts';
import type { Kind } from './message.ts';

export type FirmwareText = { kind: Kind; text: string; busy: boolean; percent: number | null }; // percent null = not known

// A Map, not an object: a code like "toString" must not find a prototype property.
const ERRORS = new Map([
  ['build_failed', 'The build failed.'],
  ['builder_lost', 'The build stopped before the end. Try again.'],
  ['not_started', 'The board did not start the download. Try again.'],
  ['download_failed', 'The download did not finish. The board kept its old firmware. Try again.'],
  ['rolled_back', 'The new firmware did not work, so the board went back to the old one.'],
  ['assets_failed', 'The firmware is installed, but fonts, images or wake word are not. Try again.'],
  ['no_answer', 'The board has not answered since the update. Check that it is on.'],
  ['interrupted', 'The update was interrupted. Try again.'],
]);

const known = (code: string) => ERRORS.get(code) ?? (Object.hasOwn(MESSAGES, code) ? MESSAGES[code] : undefined);
const done = (kind: Kind, text: string): FirmwareText => ({ kind, text, busy: false, percent: null });
const working = (text: string, percent: number | null = null): FirmwareText => ({ kind: 'info', text, busy: true, percent });

// The first match wins: the status text the card shows, or null for nothing to say.
export function firmwareText(u: BoardUpdate): FirmwareText | null {
  const pct = u.progress ?? 0;
  if (u.stage === 'build') return pct > 0 ? working(`Building the firmware: ${pct}%. You can leave this page.`, pct) : working('Preparing the build…');
  if (u.stage === 'fetch') return working('Downloading the release from GitHub…');
  if (u.stage === 'app') return working(`Downloading the firmware: ${pct}%. Keep the board on.`, pct);
  if (u.stage === 'restart') return working('The board is restarting. This can take a minute.');
  if (u.stage === 'assets') return working(`Downloading fonts, images and wake word: ${pct}%. Keep the board on.`, pct);
  if (u.error) return done('failed', known(u.error) ?? 'The update failed. Try again.');
  if (u.needs_cable) return done('warning', MESSAGES.needs_cable);
  if (u.done) return done('ok', 'Firmware installed.');
  if (u.installed !== null) return done('ok', 'The board has the firmware of this server.');
  return null;
}
