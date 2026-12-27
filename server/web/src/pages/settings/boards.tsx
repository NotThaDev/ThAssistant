import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ConfirmDialog } from '@/components/confirm';
import { Live } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useApp } from '@/App';
import { ApiFailure, errorText } from '@/lib/api';
import { getBoards, pairBoard, removeBoard, type Board } from '@/lib/boards';
import { formatDate } from '@/lib/format';
import type { Message } from '@/lib/message';

export function BoardsSection() {
  const { snack } = useApp();
  const [boards, setBoards] = useState<Board[] | null>(null); // null = first answer not here yet
  const [message, setMessage] = useState<Message | null>(null);
  const [code, setCode] = useState('');
  const [codeError, setCodeError] = useState('');
  const [pairing, setPairing] = useState(false);
  const [removeId, setRemoveId] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const seq = useRef(0); // only the newest list may write
  const headingRef = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const list = await getBoards();
      if (mine !== seq.current) return;
      setBoards(list);
      setMessage(null);
    } catch (err) {
      if (mine === seq.current) setMessage(['failed', errorText(err)]);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => {
      seq.current++;
    };
  }, [load]);

  async function pair(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const digits = code.replace(/\s/g, '');
    if (!/^\d{6}$/.test(digits)) {
      setCodeError('Enter the 6 digits shown on the board.');
      return;
    }
    setPairing(true);
    try {
      await pairBoard(digits);
      setCode('');
      setCodeError('');
      snack('Board paired');
      await load();
    } catch (err) {
      if (err instanceof ApiFailure && (err.status === 404 || err.status === 422)) {
        setCodeError('Code not found or expired. Check the code on the board.');
      } else {
        setMessage(['failed', errorText(err)]);
      }
    } finally {
      setPairing(false);
    }
  }

  async function remove(id: string) {
    setRemoving(id);
    try {
      await removeBoard(id);
      snack('Board removed');
    } catch (err) {
      // 404: the board is already gone, so the list is simply reloaded.
      if (!(err instanceof ApiFailure && err.status === 404)) {
        setRemoving(null);
        setMessage(['failed', errorText(err)]);
        return;
      }
    }
    setRemoving(null);
    await load();
    headingRef.current?.focus(); // the removed button is gone: keep focus in this section
  }

  return (
    <div className="space-y-4">
      <h2 ref={headingRef} tabIndex={-1} className="text-base font-semibold outline-none">
        Boards
      </h2>
      <form noValidate className="space-y-4" onSubmit={pair}>
        <div className="space-y-2">
          <Label htmlFor="pair-code">Pairing code</Label>
          <Input
            id="pair-code"
            type="text"
            inputMode="numeric"
            maxLength={6}
            autoComplete="off"
            value={code}
            aria-invalid={codeError ? true : undefined}
            aria-describedby={codeError ? 'pair-hint err-pair' : 'pair-hint'}
            onChange={(e) => {
              setCode(e.target.value);
              setCodeError('');
            }}
          />
          <p id="pair-hint" className="text-sm text-muted-foreground">
            The board shows this code on its screen.
          </p>
          {codeError && (
            <p id="err-pair" className="text-sm text-destructive">
              {codeError}
            </p>
          )}
        </div>
        <Button type="submit" variant="outline" disabled={pairing}>
          Pair
        </Button>
      </form>

      <Live message={message} />
      {boards?.length === 0 && <p className="text-muted-foreground">No boards paired yet.</p>}
      {boards && boards.length > 0 && (
        <ul className="space-y-2">
          {boards.map((b) => (
            <li key={b.id} className="flex items-center justify-between gap-3 rounded-lg border border-border p-3">
              <div className="min-w-0">
                <p className="font-medium break-all">{b.id}</p>
                <p className="text-sm text-muted-foreground">
                  {b.last_seen ? 'Last connection: ' + formatDate(b.last_seen) : 'Never connected'}
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                aria-label={'Remove board ' + b.id}
                disabled={removing !== null}
                onClick={() => setRemoveId(b.id)}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}

      <ConfirmDialog
        open={removeId !== null}
        title="Remove this board?"
        description="It stops working until you pair it again."
        confirmLabel="Remove"
        onConfirm={() => {
          const id = removeId;
          setRemoveId(null);
          if (id) void remove(id);
        }}
        onCancel={() => setRemoveId(null)}
      />
    </div>
  );
}
