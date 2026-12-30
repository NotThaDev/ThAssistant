import { useEffect, useRef, useState } from 'react';
import { BuildLog, FirmwareSources } from '@/components/firmware-sources';
import { ConfirmDialog } from '@/components/confirm';
import { Live, MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { Card, CardContent } from '@/components/ui/card';
import { errorText } from '@/lib/api';
import { updateFirmware, type Board } from '@/lib/boards';
import { firmwareText, type FirmwareText } from '@/lib/firmware';
import { BuildError, getFirmware, prepare, type FirmwareState, type Source } from '@/lib/firmware-source';
import type { Message } from '@/lib/message';

export function FirmwareCard({ board, onChanged }: { board: Board; onChanged: () => void }) {
  const { update } = board;
  const [firmware, setFirmware] = useState<FirmwareState | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Source | null>(null);
  const [busy, setBusy] = useState<Source | null>(null);
  const [building, setBuilding] = useState<number | null>(null); // percent, while the code is built
  const [error, setError] = useState<Message | null>(null);
  const [log, setLog] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const downloading = update.stage === 'app' || update.stage === 'assets';
  const pct = update.progress ?? 0;
  const shown: FirmwareText | null =
    building !== null ? { kind: 'info', text: `Building the firmware: ${building}%. You can keep using Tha; if you leave this page, press again to install.` } : error && update.done ? null : firmwareText(update); // the "installed" of an earlier update must not stand next to a new error

  function check() {
    setListError(null);
    getFirmware().then(setFirmware, (err: unknown) => setListError(errorText(err)));
  }

  useEffect(() => {
    check();
  }, []);

  // A build in progress is not a reason to keep the page: the chain stops with it.
  useEffect(() => () => abort.current?.abort(), []);

  const github = firmware?.github.version ?? null;
  const label = confirming === 'local' ? 'Build and install' : github !== null && github === update.installed ? 'Reinstall' : 'Update';

  async function onConfirm(source: Source) {
    if (!firmware) return;
    setConfirming(null);
    setError(null);
    setLog(null);
    setBusy(source);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const version = await prepare(source, firmware, controller.signal, setBuilding);
      setBuilding(null);
      await updateFirmware(board.id, source, version);
      onChanged();
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof BuildError) {
        setError(['failed', 'The build failed.']);
        setLog(err.message);
      } else {
        setError(['failed', errorText(err)]);
      }
    } finally {
      setBusy(null);
      setBuilding(null);
    }
  }

  return (
    <Card>
      <CardContent className="space-y-3">
        <h2 className="text-base font-semibold">Firmware</h2>
        <p className="text-sm">Installed: {update.installed ?? '—'}</p>
        {/* The percentage changes every 2 s: the screen reader gets the text without it, and only when it changes. */}
        <div aria-hidden="true">{shown && <MessageText kind={shown.kind}>{shown.text}</MessageText>}</div>
        <div role="status" className="sr-only">
          {shown && shown.text.replace(/: \d+%/, '')}
        </div>
        {downloading && <Meter label="Firmware download" value={pct} min={0} max={100} text={pct + '%'} />}
        {building !== null && <Meter label="Firmware build" value={building} min={0} max={100} text={building + '%'} />}
        <Live message={error} />
        <BuildLog text={log} />
        {!update.needs_cable && (
          <FirmwareSources
            firmware={firmware}
            error={listError}
            installed={update.installed}
            disabled={!board.live || update.stage !== null}
            busy={busy}
            labels={{ update: 'Update', reinstall: 'Reinstall', build: 'Build and install' }}
            onPick={setConfirming}
            onCheck={check}
          />
        )}
      </CardContent>
      <ConfirmDialog
        open={confirming !== null}
        title={`${label} the firmware?`}
        description={
          'The board downloads about 7 MB and restarts. It takes a few minutes, and Tha does not answer meanwhile. Wi-Fi and pairing are kept.' +
          (confirming === 'local' ? ' The build comes first: Tha keeps answering until it ends.' : '')
        }
        confirmLabel={label}
        onConfirm={() => confirming && void onConfirm(confirming)}
        onCancel={() => setConfirming(null)}
      />
    </Card>
  );
}
