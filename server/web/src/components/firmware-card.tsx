import { LoaderCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { BuildLog, FirmwareSources } from '@/components/firmware-sources';
import { ConfirmDialog } from '@/components/confirm';
import { MessageText } from '@/components/message';
import { Meter } from '@/components/meter';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { errorText } from '@/lib/api';
import { updateFirmware, type Board } from '@/lib/boards';
import { firmwareText, type FirmwareText } from '@/lib/firmware';
import { getFirmware, type FirmwareState, type Source } from '@/lib/firmware-source';

// The server owns the build and the install: this card only shows board.update.
export function FirmwareCard({ board, onChanged }: { board: Board; onChanged: () => void }) {
  const { update } = board;
  const [firmware, setFirmware] = useState<FirmwareState | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Source | null>(null);
  const [pending, setPending] = useState<Source | null>(null); // a press until the board shows its stage (5 s at most)
  const [postError, setPostError] = useState<string | null>(null);

  // The stage wins over an error of the press; a new stage, error or result ends the press.
  useEffect(() => {
    if (update.stage !== null) setPostError(null);
    setPending(null);
  }, [update.stage, update.error, update.done]);

  useEffect(() => {
    if (pending === null) return;
    const timer = setTimeout(() => setPending(null), 5000);
    return () => clearTimeout(timer);
  }, [pending]);

  function check() {
    setListError(null);
    getFirmware().then(setFirmware, (err: unknown) => setListError(errorText(err)));
  }

  // The sources again when an update starts or ends; the old rows stay on screen meanwhile.
  useEffect(() => {
    check();
  }, [update.stage, update.error]);

  const github = firmware?.github.version ?? null;
  const label = confirming === 'local' ? 'Build and install' : github !== null && github === update.installed ? 'Reinstall' : 'Update';
  const busySource = update.stage !== null ? update.source : pending;
  let shown: FirmwareText | null = firmwareText(update);
  if (update.stage === null && postError) shown = { kind: 'failed', text: postError, busy: false, percent: null };
  else if (update.stage === null && pending) shown = { kind: 'info', text: 'Starting…', busy: true, percent: null };

  async function onConfirm(source: Source) {
    if (!firmware) return;
    setConfirming(null);
    setPostError(null);
    setPending(source);
    try {
      await updateFirmware(board.id, source, source === 'github' ? (firmware.github.version ?? undefined) : undefined);
      onChanged();
    } catch (err) {
      setPending(null);
      setPostError(errorText(err));
    }
  }

  return (
    <Card>
      <CardContent className="space-y-3">
        <h2 className="text-base font-semibold">Firmware</h2>
        <p className="text-sm">Installed: {update.installed ?? '—'}</p>
        {/* The status block never changes its height or its elements during an update. */}
        <div className="space-y-2">
          <div aria-hidden="true" className="min-h-15 text-sm sm:min-h-10">
            {shown &&
              (shown.busy ? (
                <span className="inline-flex items-center gap-2">
                  <LoaderCircle aria-hidden="true" className="size-4 shrink-0 motion-safe:animate-spin" />
                  {shown.text}
                </span>
              ) : (
                <MessageText kind={shown.kind}>{shown.text}</MessageText>
              ))}
          </div>
          {/* The percentage changes often: the screen reader gets the text without it. */}
          <div role="status" className="sr-only">
            {shown && shown.text.replace(/: \d+%/, '')}
          </div>
          <div className="flex h-8 items-center">
            {shown && shown.percent !== null ? (
              <Meter label="Firmware progress" value={shown.percent} min={0} max={100} text={shown.percent + '%'} />
            ) : shown?.busy ? (
              <div aria-hidden="true" className="h-2 w-full rounded-full bg-primary/40 motion-safe:animate-pulse" />
            ) : update.log ? (
              <Dialog>
                <DialogTrigger render={<Button variant="outline" size="sm" className="w-fit" />}>Show errors</DialogTrigger>
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>Build errors</DialogTitle>
                  </DialogHeader>
                  <BuildLog text={update.log} />
                </DialogContent>
              </Dialog>
            ) : null}
          </div>
        </div>
        {!update.needs_cable && (
          <FirmwareSources
            firmware={firmware}
            error={listError}
            installed={update.installed}
            disabled={!board.live || update.stage !== null}
            busy={busySource}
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
          (confirming === 'local' ? ' The build comes first: Tha keeps answering until it ends. You can leave the page.' : '')
        }
        confirmLabel={label}
        onConfirm={() => confirming && void onConfirm(confirming)}
        onCancel={() => setConfirming(null)}
      />
    </Card>
  );
}
