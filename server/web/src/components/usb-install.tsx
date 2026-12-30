import { useEffect, useState } from 'react';
import { ConfirmDialog } from '@/components/confirm';
import { Live, MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { Button } from '@/components/ui/button';
import { api, errorText } from '@/lib/api';
import type { Message } from '@/lib/message';
import { install, installErrorText, SERVER_PLACEHOLDER, serverAddress, unsupportedReason, type FirmwareList } from '@/lib/usb-install';

export function UsbInstall() {
  const [unsupported] = useState(() => unsupportedReason(navigator, window.isSecureContext));
  const [list, setList] = useState<FirmwareList | null>(null); // null = not here yet
  const [message, setMessage] = useState<Message | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [progress, setProgress] = useState<number | null>(null); // null = still connecting
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (unsupported) return;
    api.get<FirmwareList>('/firmware').then(setList, (err) => setMessage(['failed', errorText(err)]));
  }, [unsupported]);

  // Leaving during the write would leave a half-written board.
  useEffect(() => {
    if (!installing) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [installing]);

  async function start() {
    setConfirming(false);
    let port: SerialPort;
    try {
      port = await navigator.serial.requestPort(); // must stay within the click
    } catch (err) {
      if (err instanceof DOMException && err.name === 'NotFoundError') return; // the user closed the list of ports
      setMessage(['failed', errorText(err)]);
      return;
    }
    setMessage(null);
    setDone(false);
    setProgress(null);
    setInstalling(true);
    try {
      await install(port, setProgress);
      setDone(true);
    } catch (err) {
      setMessage(['failed', installErrorText(err)]);
    } finally {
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
      ) : list && list.version === null ? (
        <MessageText kind="info">No firmware has been published for this server yet.</MessageText>
      ) : (
        <>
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
          {list && list.version !== null && (
            <Button type="button" variant="outline" className="w-fit" disabled={installing} onClick={() => setConfirming(true)}>
              Install over USB
            </Button>
          )}
        </>
      )}
      <ConfirmDialog
        open={confirming}
        title="Install the firmware?"
        description="This replaces the software on the board you choose next. It takes about two minutes: keep the cable connected and this page open. A Wi-Fi network and a pairing already saved by Tha are kept."
        confirmLabel="Choose the board"
        onConfirm={() => void start()}
        onCancel={() => setConfirming(false)}
      />
    </div>
  );
}
