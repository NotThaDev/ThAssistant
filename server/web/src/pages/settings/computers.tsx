import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ConfirmDialog } from '@/components/confirm';
import { Live, MessageText } from '@/components/message';
import { BoardsListSkeleton, Loading } from '@/components/skeletons';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useApp } from '@/App';
import { Section } from './section';
import { ApiFailure, errorText } from '@/lib/api';
import { getComputers, removeComputer, renameComputer, setDefaultComputer, type ComputerList } from '@/lib/computers';
import { formatDate } from '@/lib/format';
import type { Message } from '@/lib/message';

const INVALID_NAME = "Use 1 to 32 letters, digits, spaces or - _ ' .";

export function ComputersSection() {
  const { snack } = useApp();
  const [list, setList] = useState<ComputerList | null>(null); // null = first answer not here yet
  const [message, setMessage] = useState<Message | null>(null);
  const [renameId, setRenameId] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [renameError, setRenameError] = useState('');
  const [renaming, setRenaming] = useState(false);
  const [removeId, setRemoveId] = useState<string | null>(null);
  const seq = useRef(0); // only the newest list may write
  const renameInput = useRef<HTMLInputElement>(null);
  const focusBack = useRef<string | null>(null); // the Rename button to focus after the form closes
  const headingRef = useRef<HTMLHeadingElement>(null);

  // A silent load (the 5-second refresh) never replaces a message.
  const load = useCallback(async (silent = false) => {
    const mine = ++seq.current;
    try {
      const data = await getComputers();
      if (mine !== seq.current) return;
      setList(data);
      if (!silent) setMessage(null);
    } catch (err) {
      if (mine === seq.current && !silent) setMessage(['failed', errorText(err)]);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => {
      seq.current++;
    };
  }, [load]);

  // Refresh so a newly paired computer appears; paused while a rename or a dialog is open.
  useEffect(() => {
    if (renameId !== null || removeId !== null) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load(true);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [renameId, removeId, load]);

  useEffect(() => {
    if (renameId !== null) {
      renameInput.current?.focus();
    } else if (focusBack.current) {
      document.getElementById('computer-rename-' + focusBack.current)?.focus();
      focusBack.current = null;
    }
  }, [renameId]);

  function startRename(id: string, name: string) {
    setDraft(name);
    setRenameError('');
    setRenameId(id);
  }

  function closeRename(id: string) {
    focusBack.current = id;
    setRenameError('');
    setRenameId(null);
  }

  async function rename(e: FormEvent<HTMLFormElement>, id: string) {
    e.preventDefault();
    const name = draft.trim();
    if (!name) {
      setRenameError(INVALID_NAME);
      renameInput.current?.focus();
      return;
    }
    setRenaming(true);
    try {
      await renameComputer(id, name);
      snack('Computer renamed');
      closeRename(id);
      await load();
    } catch (err) {
      if (err instanceof ApiFailure && err.status === 404) {
        closeRename(id); // the computer is gone: the list shows it
        await load();
      } else {
        setRenameError(err instanceof ApiFailure && err.status === 422 ? INVALID_NAME : errorText(err));
        renameInput.current?.focus();
      }
    } finally {
      setRenaming(false);
    }
  }

  async function makeDefault(id: string) {
    try {
      await setDefaultComputer(id);
      snack('Default computer changed');
    } catch (err) {
      if (!(err instanceof ApiFailure && err.status === 404)) {
        setMessage(['failed', errorText(err)]);
        return;
      }
    }
    await load();
    headingRef.current?.focus(); // the button leaves: keep focus in this section
  }

  async function remove(id: string) {
    try {
      await removeComputer(id);
      snack('Computer removed');
    } catch (err) {
      // 404: the computer is already gone, so the list is simply reloaded.
      if (!(err instanceof ApiFailure && err.status === 404)) {
        setMessage(['failed', errorText(err)]);
        return;
      }
    }
    await load();
    headingRef.current?.focus(); // the removed button is gone: keep focus in this section
  }

  const computers = list?.computers ?? [];

  return (
    <Section title="Computers" description="The computers Tha can control by voice." headingRef={headingRef}>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {list && !list.available ? (
          <div>
            <MessageText kind="warning">Computers cannot connect: set SECRET_KEY in .env and restart the server.</MessageText>
          </div>
        ) : (
          <div className="space-y-2">
            <p>To add a Mac with Apple Silicon:</p>
            <ol className="list-decimal space-y-1 pl-5">
              <li>
                Download the latest "Tha for Mac" from the{' '}
                <a className="underline" href="https://github.com/NotThaDev/ThAssistant/releases" target="_blank" rel="noreferrer">
                  releases
                </a>{' '}
                and drag Tha to Applications.
              </li>
              <li>
                Open it. macOS blocks it the first time:{' '}
                <a
                  className="underline"
                  href="https://github.com/NotThaDev/ThAssistant/blob/main/docs/computer.md#install-it-on-a-mac"
                  target="_blank"
                  rel="noreferrer"
                >
                  what to do
                </a>
                .
              </li>
              <li>Type the address of the server, then the code shown on Tha's screen.</li>
            </ol>
          </div>
        )}
        <div className="min-w-0 space-y-2">
          <Loading active={list === null && !message}>
            <BoardsListSkeleton />
          </Loading>
          {list && computers.length === 0 && <p className="text-muted-foreground">No computers paired yet.</p>}
          {computers.length > 0 && (
            <ul className="space-y-2">
              {computers.map((c) => (
                <li key={c.id} className="rounded-lg border border-border p-3">
                  {renameId === c.id ? (
                    <form
                      noValidate
                      className="space-y-2"
                      onSubmit={(e) => void rename(e, c.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Escape') closeRename(c.id);
                      }}
                    >
                      <Label htmlFor={'computer-name-' + c.id}>New name</Label>
                      <div className="flex flex-wrap gap-2">
                        <Input
                          id={'computer-name-' + c.id}
                          ref={renameInput}
                          className="min-w-0 flex-1"
                          type="text"
                          maxLength={32}
                          autoComplete="off"
                          value={draft}
                          aria-invalid={renameError ? true : undefined}
                          aria-describedby={'computer-name-error-' + c.id}
                          onChange={(e) => {
                            setDraft(e.target.value);
                            setRenameError('');
                          }}
                        />
                        <Button type="submit" variant="outline" disabled={renaming}>
                          Save
                        </Button>
                        <Button type="button" variant="outline" disabled={renaming} onClick={() => closeRename(c.id)}>
                          Cancel
                        </Button>
                      </div>
                      <p id={'computer-name-error-' + c.id} aria-live="polite" className="text-sm text-destructive">
                        {renameError}
                      </p>
                    </form>
                  ) : (
                    <div className="space-y-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="font-medium break-all">{c.name}</p>
                          {c.is_default && (
                            <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">Default</span>
                          )}
                        </div>
                        <p className={c.online ? 'text-sm text-success' : 'text-sm text-muted-foreground'}>
                          {c.online ? 'Connected' : 'Not connected'}
                        </p>
                        <p className="text-sm text-muted-foreground">
                          {c.last_seen ? 'Last connection: ' + formatDate(c.last_seen) : 'Never connected'}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          id={'computer-rename-' + c.id}
                          type="button"
                          variant="outline"
                          aria-label={'Rename ' + c.name}
                          onClick={() => startRename(c.id, c.name)}
                        >
                          Rename
                        </Button>
                        {!c.is_default && computers.length > 1 && (
                          <Button
                            type="button"
                            variant="outline"
                            aria-label={'Set ' + c.name + ' as default'}
                            onClick={() => void makeDefault(c.id)}
                          >
                            Set as default
                          </Button>
                        )}
                        <Button
                          type="button"
                          variant="outline"
                          aria-label={'Remove ' + c.name}
                          onClick={() => setRemoveId(c.id)}
                        >
                          Remove
                        </Button>
                      </div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <Live message={message} />

      <ConfirmDialog
        open={removeId !== null}
        title="Remove this computer?"
        description="Tha can no longer control it until you pair it again."
        confirmLabel="Remove"
        onConfirm={() => {
          const id = removeId;
          setRemoveId(null);
          if (id) void remove(id);
        }}
        onCancel={() => setRemoveId(null)}
      />
    </Section>
  );
}
