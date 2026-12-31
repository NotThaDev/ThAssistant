import { api, ApiFailure } from './api.ts';

export type Source = 'github' | 'local';

export type FirmwareState = {
  github: { state: 'ok' | 'none' | 'unreachable'; version: string | null };
  local: { version: string | null; state: 'off' | 'idle' | 'building' | 'done' | 'failed'; percent: number; error: string | null };
};

export type FirmwareFiles = { version: string; parts: { name: string; address: number; size: number }[] };

// The message is the error lines of the build, shown as they are.
export class BuildError extends Error {}

export function getFirmware() {
  return api.get<FirmwareState>('/firmware');
}

export function firmwareFiles(source: Source, version: string) {
  return api.get<FirmwareFiles>(`/firmware/${source}/${version}`);
}

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason);
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal.reason);
    };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

// Returns the version to install. The build goes on in the server even when the signal stops the polling.
export async function prepare(
  source: Source,
  firmware: FirmwareState,
  signal: AbortSignal,
  onBuild: (percent: number) => void,
  pollMs = 1000,
): Promise<string> {
  if (source === 'github') {
    if (firmware.github.version === null) throw new ApiFailure(503, 'github_unavailable');
    return firmware.github.version;
  }
  await api.post('/firmware/build');
  for (;;) {
    await sleep(pollMs, signal);
    const { local } = await getFirmware();
    if (signal.aborted) throw signal.reason;
    if (local.state === 'building') {
      onBuild(local.percent);
      continue;
    }
    if (local.state === 'done' && local.version) return local.version;
    // "idle" or "off" while we wait: the builder was restarted and the build is lost.
    throw new BuildError(local.state === 'failed' ? (local.error ?? 'The build failed.') : 'The builder was restarted. Try again.');
  }
}
