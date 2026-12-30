import { useState } from 'react';
import { ConfirmDialog } from '@/components/confirm';
import { LoadingButton } from '@/components/loading-button';
import { Live, MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { Card, CardContent } from '@/components/ui/card';
import { errorText } from '@/lib/api';
import { updateFirmware, type Board } from '@/lib/boards';
import { firmwareText } from '@/lib/firmware';
import type { Message } from '@/lib/message';

export function FirmwareCard({ board, onChanged }: { board: Board; onChanged: () => void }) {
  const { update } = board;
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Message | null>(null);
  const label = update.outdated ? 'Update' : 'Reinstall';
  const status = firmwareText(update);
  const downloading = update.stage === 'app' || update.stage === 'assets';
  const pct = update.progress ?? 0;

  async function onConfirm() {
    setConfirming(false);
    setError(null);
    setBusy(true);
    try {
      await updateFirmware(board.id);
      onChanged();
    } catch (err) {
      setError(['failed', errorText(err)]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardContent className="space-y-3">
        <h2 className="text-base font-semibold">Firmware</h2>
        <p className="text-sm">
          Installed: {update.installed ?? '—'} · On this server: {update.available ?? '—'}
        </p>
        {/* The percentage changes every 2 s: the screen reader gets the text without it, and only when it changes. */}
        <div aria-hidden="true">{status && <MessageText kind={status.kind}>{status.text}</MessageText>}</div>
        <div role="status" className="sr-only">
          {status && status.text.replace(/: \d+%/, '')}
        </div>
        {downloading && <Meter label="Firmware download" value={pct} min={0} max={100} text={pct + '%'} />}
        <Live message={error} />
        {update.available !== null && !update.needs_cable && (
          <LoadingButton
            variant="outline"
            className="w-fit"
            loading={busy}
            loadingLabel="Starting the update"
            disabled={!board.live || update.stage !== null}
            onClick={() => setConfirming(true)}
          >
            {label}
          </LoadingButton>
        )}
      </CardContent>
      <ConfirmDialog
        open={confirming}
        title={`${label} the firmware?`}
        description="The board downloads about 7 MB and restarts. It takes a few minutes, and Tha does not answer meanwhile. Wi-Fi and pairing are kept."
        confirmLabel={label}
        onConfirm={() => void onConfirm()}
        onCancel={() => setConfirming(false)}
      />
    </Card>
  );
}
