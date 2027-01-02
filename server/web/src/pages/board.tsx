import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router';
import { FirmwareCard } from '@/components/firmware-card';
import { Live, MessageText } from '@/components/message';
import { BoardSkeleton, Loading } from '@/components/skeletons';
import { TurnView } from '@/components/turn';
import { Button, buttonVariants } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { Slider } from '@/components/ui/slider';
import { errorText } from '@/lib/api';
import { getBoards, sendCommand, sendMessage, type Board, type Command } from '@/lib/boards';
import { STATE_TEXT, timerText, wifiText } from '@/lib/format';
import { getHistory, type Turn } from '@/lib/history';
import type { Message } from '@/lib/message';
import { cn } from '@/lib/utils';

const BOARD_POLL_MS = 1000; // Tha often thinks for about a second
const SLIDER_HOLD_MS = 4000; // after a change, polled data does not move that slider

type SliderName = 'volume' | 'brightness';
type Hold = { dragging: boolean; until: number };

const freshHolds = (): Record<SliderName, Hold> => ({
  volume: { dragging: false, until: 0 },
  brightness: { dragging: false, until: 0 },
});
const holdFor = (): Hold => ({ dragging: false, until: Date.now() + SLIDER_HOLD_MS });
const held = (h: Hold) => h.dragging || Date.now() < h.until;
// Base UI passes a number for one thumb and an array for many: we only have one.
const first = (v: number | readonly number[]) => (typeof v === 'number' ? v : (v[0] ?? 0));

export function BoardPage() {
  const [boards, setBoards] = useState<Board[] | null>(null); // null = first answer not here yet
  const [picked, setPicked] = useState<string | null>(null);
  const [turn, setTurn] = useState<Turn | null>(null);
  const [pollError, setPollError] = useState<Message | null>(null);
  const [commandError, setCommandError] = useState<Message | null>(null);
  const [volume, setVolume] = useState(0);
  const [brightness, setBrightness] = useState(10);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<Message | null>(null);
  const pickedRef = useRef<string | null>(null);
  const holds = useRef(freshHolds());
  const restartRef = useRef<() => void>(() => {});
  const inputRef = useRef<HTMLInputElement>(null);

  // One loop per mount. StrictMode mounts twice: the first run's cleanup stops it for good.
  useEffect(() => {
    let alive = true; // false after unmount: a request still in flight must not write
    let running = false;
    let seq = 0; // only the newest poll may write
    let timer = 0;

    async function poll() {
      window.clearTimeout(timer);
      const mine = ++seq;
      const current = () => alive && running && mine === seq;
      const id = pickedRef.current;
      try {
        const list = await getBoards();
        if (!current()) return;
        const next = list.some((b) => b.id === id) ? id : (list[0]?.id ?? null);
        pickedRef.current = next;
        setBoards(list);
        setPicked(next);
        const live = list.find((b) => b.id === next)?.live ?? null;
        if (live) {
          if (!held(holds.current.volume)) setVolume(live.volume);
          if (!held(holds.current.brightness)) setBrightness(live.brightness);
        }
        if (next) {
          const data = await getHistory(next, 1);
          if (!current()) return;
          setTurn(data.turns[0] ?? null);
        } else {
          setTurn(null);
        }
        setPollError(null);
      } catch (err) {
        if (current()) {
          setCommandError(null); // the newer problem is the one to show
          setPollError(['failed', errorText(err)]);
        }
      } finally {
        // Scheduled only after this request ended, so requests never pile up.
        if (current()) timer = window.setTimeout(poll, BOARD_POLL_MS);
      }
    }

    function stop() {
      running = false;
      seq++; // drops a request in flight: its answer would be stale
      window.clearTimeout(timer);
    }
    function restart() {
      stop();
      if (!document.hidden) {
        running = true;
        void poll();
      }
    }
    function onVisibility() {
      if (document.hidden) stop();
      else restart();
    }

    restartRef.current = restart;
    document.addEventListener('visibilitychange', onVisibility);
    restart();
    return () => {
      alive = false;
      stop();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);

  // A cancelled drag sends no commit: without this the slider would stay held for ever.
  useEffect(() => {
    const release = () => {
      holds.current.volume.dragging = false;
      holds.current.brightness.dragging = false;
    };
    window.addEventListener('pointerup', release);
    window.addEventListener('pointercancel', release);
    return () => {
      window.removeEventListener('pointerup', release);
      window.removeEventListener('pointercancel', release);
    };
  }, []);

  function pickBoard(id: string) {
    pickedRef.current = id;
    setPicked(id);
    setTurn(null);
    setPollError(null);
    setCommandError(null);
    setSendError(null);
    holds.current = freshHolds();
    restartRef.current();
  }

  // The board that was selected when the call started: an error for another board is not shown.
  async function runCommand(cmd: Command) {
    const id = pickedRef.current;
    if (!id) return;
    try {
      await sendCommand(id, cmd);
      setCommandError(null);
    } catch (err) {
      if (id === pickedRef.current) setCommandError(['failed', errorText(err)]);
    }
  }

  async function onSend(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = text.trim();
    const id = pickedRef.current;
    if (!body || !id) return;
    setText('');
    setSendError(null);
    setSending(true);
    inputRef.current?.focus();
    try {
      await sendMessage(id, body);
    } catch (err) {
      setText((now) => now || body); // back only if the user has not typed anything new
      if (id === pickedRef.current) setSendError(['failed', errorText(err)]);
    } finally {
      setSending(false);
    }
  }

  const selected = boards?.find((b) => b.id === picked) ?? boards?.[0] ?? null;
  const stage = selected?.update.stage;
  const updating = stage === 'app' || stage === 'restart' || stage === 'assets'; // the board is busy; a build or a fetch does not stop it
  const live = updating ? null : (selected?.live ?? null); // during an update the board counts as not connected

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Board</h1>
        {boards && boards.length > 1 && (
          <div className="flex items-center gap-2">
            <Label htmlFor="board-select">Board</Label>
            <NativeSelect id="board-select" value={selected?.id ?? ''} onChange={(e) => pickBoard(e.target.value)}>
              {boards.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.id}
                </option>
              ))}
            </NativeSelect>
          </div>
        )}
      </div>
      <Live message={commandError ?? pollError} />

      <Loading active={boards === null && !pollError}>
        <BoardSkeleton />
      </Loading>

      {boards?.length === 0 && (
        <div className="space-y-3 rounded-xl border border-border bg-card p-4">
          <p>No boards paired yet.</p>
          <Link to="/settings" className={cn(buttonVariants({ variant: 'outline' }), 'w-fit')}>
            Pair a board in Settings
          </Link>
        </div>
      )}

      {selected && (
        <>
          <dl className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
            <Tile label="Connection">
              <MessageText kind={live ? 'ok' : updating ? 'info' : 'failed'}>{live ? 'Connected' : updating ? 'Updating' : 'Not connected'}</MessageText>
            </Tile>
            <Tile label="Tha">{live ? STATE_TEXT[live.state] : '—'}</Tile>
            <Tile label="Battery">{live && live.battery !== null ? live.battery + '%' : '—'}</Tile>
            <Tile label="Wi-Fi">{wifiText(live ? live.rssi : null)}</Tile>
            <Tile label="Firmware">{live ? live.firmware || '—' : '—'}</Tile>
            <Tile label="Timer">{timerText(live)}</Tile>
          </dl>
          {/* Not during an update: it would push the page down, and the Connection tile already says it. */}
          {!live && !updating && <p className="text-muted-foreground">The board is not connected, so its controls are off.</p>}

          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardContent className="space-y-2">
                <h2 className="text-base font-semibold">Sound and screen</h2>
                <LevelSlider
                  id="board-volume-label"
                  label="Volume"
                  min={0}
                  value={volume}
                  disabled={!live}
                  onChange={(v) => {
                    holds.current.volume.dragging = true;
                    setVolume(first(v));
                  }}
                  onCommit={(v) => {
                    holds.current.volume = holdFor();
                    void runCommand({ volume: first(v) });
                  }}
                />
                <LevelSlider
                  id="board-brightness-label"
                  label="Brightness"
                  min={10}
                  value={brightness}
                  disabled={!live}
                  onChange={(v) => {
                    holds.current.brightness.dragging = true;
                    setBrightness(first(v));
                  }}
                  onCommit={(v) => {
                    holds.current.brightness = holdFor();
                    void runCommand({ brightness: first(v) });
                  }}
                />
              </CardContent>
            </Card>

            <Card>
              <CardContent className="space-y-3">
                <h2 className="text-base font-semibold">Controls</h2>
                <div className="grid grid-cols-2 gap-2">
                  <Button variant="outline" disabled={!live || live.state !== 'waiting'} onClick={() => runCommand({ wake: true })}>
                    Wake up
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ sleep: true })}>
                    Sleep
                  </Button>
                  <Button variant="outline" disabled={!live?.ringing} onClick={() => runCommand({ stop_ringing: true })}>
                    Stop ringing
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ dashboard: 'meteo' })}>
                    Show weather
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ dashboard: 'orologio' })}>
                    Show clock
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ dashboard: 'consumi' })}>
                    Show AI usage
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ dashboard: 'stato' })}>
                    Show board status
                  </Button>
                  <Button variant="outline" disabled={!live} onClick={() => runCommand({ dashboard: 'none' })}>
                    Close dashboard
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>

          <FirmwareCard key={selected.id} board={selected} onChanged={() => restartRef.current()} />

          <div className={cn('grid items-start gap-4', turn && 'xl:grid-cols-2')}>
            <Card>
              <CardContent className="space-y-3">
                <h2 className="text-base font-semibold">Write to Tha</h2>
                <form noValidate className="space-y-3" onSubmit={onSend}>
                  <div className="flex items-end gap-2">
                    <div className="min-w-0 flex-1 space-y-2">
                      <Label htmlFor="board-text">Message</Label>
                      <Input
                        id="board-text"
                        ref={inputRef}
                        type="text"
                        maxLength={500}
                        autoComplete="off"
                        value={text}
                        disabled={!live}
                        onChange={(e) => setText(e.target.value)}
                      />
                    </div>
                    <Button type="submit" disabled={!live || sending}>
                      Send
                    </Button>
                  </div>
                  <Live message={sendError} role="alert" />
                </form>
              </CardContent>
            </Card>

            {turn && (
              <Card>
                <CardContent className="space-y-3">
                  <h2 className="text-base font-semibold">Latest exchange</h2>
                  <TurnView turn={turn} />
                </CardContent>
              </Card>
            )}
          </div>
        </>
      )}
    </>
  );
}

function Tile({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-2 rounded-xl border border-border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      {/* Room for two lines where the tiles are narrow, so the page stays still when a value becomes "—". */}
      <dd className="font-medium break-words max-md:min-h-12 xl:min-h-12">{children}</dd>
    </div>
  );
}

function LevelSlider({
  id,
  label,
  min,
  value,
  disabled,
  onChange,
  onCommit,
}: {
  id: string;
  label: string;
  min: number;
  value: number;
  disabled: boolean;
  onChange: (v: number | readonly number[]) => void;
  onCommit: (v: number | readonly number[]) => void;
}) {
  return (
    <div className="space-y-2 py-3">
      <div className="flex items-center justify-between text-sm">
        <span id={id} className="font-medium">
          {label}
        </span>
        <span>{value}%</span>
      </div>
      <Slider
        aria-labelledby={id}
        min={min}
        max={100}
        value={[value]}
        disabled={disabled}
        onValueChange={onChange}
        onValueCommitted={onCommit}
      />
    </div>
  );
}
