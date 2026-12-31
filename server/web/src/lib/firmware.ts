import { MESSAGES } from './api.ts';
import type { BoardUpdate } from './boards.ts';
import type { Kind } from './message.ts';

export type FirmwareText = { kind: Kind; text: string };

// A Map, not an object: a code like "toString" must not find a prototype property.
const ERRORS = new Map([
  ['not_started', 'The board did not start the download. Try again.'],
  ['download_failed', 'The download did not finish. The board kept its old firmware. Try again.'],
  ['rolled_back', 'The new firmware did not work, so the board went back to the old one.'],
  ['assets_failed', 'The firmware is installed, but fonts, images or wake word are not. Try again.'],
  ['no_answer', 'The board has not answered since the update. Check that it is on.'],
  ['interrupted', 'The server restarted during the update. Try again.'],
]);

// The first match wins: the status text the card shows, or null for nothing to say.
export function firmwareText(u: BoardUpdate): FirmwareText | null {
  const pct = (u.progress ?? 0) + '%';
  if (u.stage === 'app') return { kind: 'info', text: `Downloading the firmware: ${pct}. Keep the board on.` };
  if (u.stage === 'restart') return { kind: 'info', text: 'The board is restarting. This can take a minute.' };
  if (u.stage === 'assets') return { kind: 'info', text: `Downloading fonts, images and wake word: ${pct}. Keep the board on.` };
  if (u.error) return { kind: 'failed', text: ERRORS.get(u.error) ?? 'The update failed. Try again.' };
  if (u.available === null) return { kind: 'info', text: 'No firmware has been published for this server yet.' };
  if (u.needs_cable) return { kind: 'warning', text: MESSAGES.needs_cable };
  if (u.done) return { kind: 'ok', text: 'Firmware installed.' };
  if (u.outdated) return { kind: 'info', text: 'A new firmware is available.' };
  if (u.installed !== null) return { kind: 'ok', text: 'The board has the firmware of this server.' };
  return null;
}
