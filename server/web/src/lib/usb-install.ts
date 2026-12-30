import { ApiFailure, errorText } from './api.ts';
import { firmwareFiles, type FirmwareFiles, type Source } from './firmware-source.ts';

export const SERVER_PLACEHOLDER = '<address of the server>'; // the page cannot know the LAN address when it is opened on localhost

export function unsupportedReason(nav: object, secure: boolean): string | null {
  if (!secure) return 'Installing over USB works only when this page is open on localhost or over HTTPS.';
  if (!('serial' in nav)) return 'This browser cannot use USB. Open this page in Chrome or Edge on a computer.';
  return null;
}

export function serverAddress(hostname: string): string {
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(hostname);
  return `http://${local ? SERVER_PLACEHOLDER : hostname}:8001/xiaozhi/ota/`;
}

// Whole percent over all the parts, by bytes: `written` is the progress inside file `index`.
export function overallProgress(sizes: number[], index: number, written: number): number {
  const total = sizes.reduce((sum, size) => sum + size, 0);
  if (total === 0) return 0;
  const before = sizes.slice(0, index).reduce((sum, size) => sum + size, 0);
  const done = before + Math.min(written, sizes[index] ?? 0);
  return Math.min(100, Math.floor((done * 100) / total));
}

export type InstallCode = 'port_busy' | 'no_answer' | 'wrong_board' | 'write_failed' | 'unplugged';

export class InstallError extends Error {
  readonly code: InstallCode;

  constructor(code: InstallCode) {
    super(code);
    this.code = code;
  }
}

const TEXT: Record<InstallCode, string> = {
  port_busy: 'The board is in use by another program or tab. Close it and try again.',
  no_answer: 'The board does not answer. Unplug it, hold BOOT while you plug it back in, then try again.',
  wrong_board: 'This is not a Freenove ESP32-S3 board with 16 MB of memory. Nothing was written.',
  write_failed: 'The installation stopped. The board may not start until you install again: leave it connected and try again.',
  unplugged: 'The board was unplugged. Connect it and press the button again: the build is ready.',
};

export function installErrorText(err: unknown): string {
  return err instanceof InstallError ? TEXT[err.code] : errorText(err);
}

async function download(path: string, size: number): Promise<Uint8Array> {
  let res: Response;
  try {
    res = await fetch('/api/firmware/' + path, { credentials: 'same-origin' });
  } catch {
    throw new ApiFailure(0, 'network');
  }
  if (!res.ok) throw new ApiFailure(res.status, 'http_' + res.status);
  const data = new Uint8Array(await res.arrayBuffer());
  if (data.length !== size) throw new ApiFailure(res.status, 'bad_response');
  return data;
}

// Downloads everything before the board is touched: a failed download must not leave a half-written board.
export async function install(port: SerialPort, source: Source, version: string, onProgress: (percent: number) => void): Promise<void> {
  const list: FirmwareFiles = await firmwareFiles(source, version);
  const files = await Promise.all(list.parts.map((part) => download(`${source}/${version}/${part.name}`, part.size)));
  const sizes = list.parts.map((part) => part.size);

  // Chrome fails to open a port that another program or tab holds. esptool-js opens it later, where that
  // failure would look like a board that does not answer.
  try {
    await port.open({ baudRate: 115200 });
  } catch {
    throw new InstallError('port_busy');
  }
  await port.close();

  const { ESPLoader, Transport } = await import('esptool-js');
  const transport = new Transport(port, false);
  let connected: InstanceType<typeof ESPLoader> | null = null;
  try {
    const loader = new ESPLoader({
      transport,
      baudrate: 460800,
      romBaudrate: 115200,
      terminal: { clean() {}, writeLine() {}, write() {} },
    });
    try {
      await loader.main();
    } catch {
      throw new InstallError('no_answer');
    }
    connected = loader;
    const isTarget = await loader.detectFlashSize().then(
      (size) => loader.chip.CHIP_NAME === 'ESP32-S3' && size === '16MB',
      () => false,
    );
    if (!isTarget) throw new InstallError('wrong_board');
    try {
      await loader.writeFlash({
        fileArray: files.map((data, i) => ({ data, address: list.parts[i].address })),
        flashMode: 'keep',
        flashFreq: 'keep',
        flashSize: 'keep',
        eraseAll: false, // Wi-Fi and pairing live in an area that is not written
        compress: true,
        reportProgress: (index, written) => onProgress(overallProgress(sizes, index, written)),
      });
    } catch {
      throw new InstallError('write_failed');
    }
  } finally {
    // Also a refused board goes back to its own program. The reset can cut the USB connection: not a failure.
    await connected?.after('hard_reset').catch(() => {});
    await transport.disconnect().catch(() => {}); // a cable pulled out must not hide the real error
  }
}
