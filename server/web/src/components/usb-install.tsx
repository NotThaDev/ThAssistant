import { useEffect, useRef, useState } from 'react';
import { BuildLog, FirmwareSources } from '@/components/firmware-sources';
import { ConfirmDialog } from '@/components/confirm';
import { Live, MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { errorText } from '@/lib/api';
import { BuildError, getFirmware, prepare, type FirmwareState, type Source } from '@/lib/firmware-source';
import type { Message } from '@/lib/message';
import { install, installErrorText, InstallError, SERVER_PLACEHOLDER, serverAddress, unsupportedReason } from '@/lib/usb-install';

export function UsbInstall() {
  const [unsupported] = useState(() => unsupportedReason(navigator, window.isSecureContext));
  const [firmware, setFirmware] = useState<FirmwareState | null>(null); // null = not here yet
  const [listError, setListError] = useState<string | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [log, setLog] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Source | null>(null);
  const [busy, setBusy] = useState<Source | null>(null);
  const [building, setBuilding] = useState<number | null>(null);
  const [installing, setInstalling] = useState(false);
  const [progress, setProgress] = useState<number | null>(null); // null = still connecting
  const [done, setDone] = useState(false);
  const abort = useRef<AbortController | null>(null);

  function check() {
    setListError(null);
    getFirmware().then(setFirmware, (err: unknown) => setListError(errorText(err)));
  }

  useEffect(() => {
    if (!unsupported) check();
  }, [unsupported]);

  useEffect(() => () => abort.current?.abort(), []);

  // Leaving during the write would leave a half-written board.
  useEffect(() => {
    if (!installing) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [installing]);

  async function start(source: Source) {
    setConfirming(null);
    const fw = firmware;
    if (!fw) return;
    let port: SerialPort;
    try {
      port = await navigator.serial.requestPort(); // must stay within the click
    } catch (err) {
      if (err instanceof DOMException && err.name === 'NotFoundError') return; // the user closed the list of ports
      setMessage(['failed', errorText(err)]);
      return;
    }
    const controller = new AbortController();
    abort.current = controller;
    setMessage(null);
    setLog(null);
    setDone(false);
    setProgress(null);
    setBusy(source);
    try {
      const version = await prepare(source, fw, controller.signal, setBuilding);
      setBuilding(null);
      if ((port as { connected?: boolean }).connected === false) throw new InstallError('unplugged');
      setBusy(null);
      setInstalling(true);
      await install(port, source, version, setProgress);
      setDone(true);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof BuildError) {
        setMessage(['failed', 'The build failed.']);
        setLog(err.message);
      } else {
        setMessage(['failed', installErrorText(err)]);
      }
    } finally {
      setBusy(null);
      setBuilding(null);
      setInstalling(false);
    }
  }

  const address = serverAddress(window.location.hostname);
  const pct = progress ?? 0;

  return (
    <div className="space-y-3">
      <h3 className="text-base font-semibold">New board</h3>
      <p className="text-sm text-muted-foreground">
        For a Freenove ESP32-S3 2.8" with no firmware of Tha yet, or one that does not start. Connect it by USB to this computer.
      </p>
      {unsupported ? (
        <MessageText kind="info">{unsupported}</MessageText>
      ) : (
        <>
          {building !== null && (
            <>
              {/* The percentage changes often: the screen reader gets the text without it. */}
              <div aria-hidden="true">
                <MessageText kind="info">{`Building the firmware: ${building}%.`}</MessageText>
              </div>
              <div role="status" className="sr-only">
                Building the firmware.
              </div>
              <Meter label="Firmware build" value={building} min={0} max={100} text={building + '%'} />
            </>
          )}
          {installing && (
            <>
              {/* The percentage changes often: the screen reader gets the text without it. */}
              <div aria-hidden="true">
                <MessageText kind="info">
                  {progress === null ? 'Connecting to the board…' : `Installing: ${progress}%. Keep the cable connected.`}
                </MessageText>
              </div>
              <div role="status" className="sr-only">
                {progress === null ? 'Connecting to the board…' : 'Installing. Keep the cable connected.'}
              </div>
              <Meter label="Installation" value={pct} min={0} max={100} text={pct + '%'} />
            </>
          )}
          <Live message={message} />
          <BuildLog text={log} />
          {done && (
            <div className="space-y-3">
              <MessageText kind="ok">Firmware installed.</MessageText>
              <div className="space-y-2">
                <p className="font-medium">What to do now</p>
                <ol className="list-decimal space-y-2 pl-5 text-sm">
                  <li>On your phone, join the Wi-Fi network whose name is on the screen of the board, and open the address shown there.</li>
                  <li>
                    Open Advanced, enter this as Custom OTA URL and save: <code className="break-all">{address}</code>
                    {address.includes(SERVER_PLACEHOLDER) && (
                      <span className="block text-muted-foreground">
                        Use the address of the computer that runs the server on your network, for example its IP address.
                      </span>
                    )}
                  </li>
                  <li>Choose your Wi-Fi and enter its password.</li>
                  <li>Enter the code shown by the board in Pairing code, above.</li>
                </ol>
                <p className="text-sm text-muted-foreground">A board that already knows your Wi-Fi and this server skips these steps.</p>
              </div>
            </div>
          )}
          <FirmwareSources
            firmware={firmware}
            error={listError}
            installed={null}
            disabled={installing}
            busy={busy}
            labels={{ update: 'Install', reinstall: 'Install', build: 'Build and install' }}
            onPick={setConfirming}
            onCheck={check}
          />
        </>
      )}
      <ConfirmDialog
        open={confirming !== null}
        title={confirming === 'local' ? 'Build and install the firmware?' : 'Install the firmware?'}
        description={
          (confirming === 'local' ? 'You choose the board now, then the build starts, if something changed. ' : '') +
          'This replaces the software on the board you choose next. Writing takes about two minutes: keep the cable connected and this page open. A Wi-Fi network and a pairing already saved by Tha are kept.'
        }
        confirmLabel="Choose the board"
        onConfirm={() => confirming && void start(confirming)}
        onCancel={() => setConfirming(null)}
      />
    </div>
  );
}
