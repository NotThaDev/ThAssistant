import { Autocomplete } from '@base-ui/react/autocomplete';
import { LoaderCircle, Search } from 'lucide-react';
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react';
import { Live } from '@/components/message';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { errorText } from '@/lib/api';
import type { Message } from '@/lib/message';
import { searchCities, type City, type Settings, type WeatherCity } from '@/lib/settings';

const DEBOUNCE_MS = 300;

export type CityHandle = { focusSearch: () => void }; // Save uses it to send the user to the results

type Props = {
  ref?: Ref<CityHandle>;
  saved: Settings | null;
  query: string;
  error?: string;
  onQuery: (text: string) => void;
  onPick: (pick: WeatherCity) => void;
};

const ids = (...xs: Array<string | false | null | undefined>) => xs.filter(Boolean).join(' ') || undefined;
const fullName = (c: City) => [c.name, c.region, c.country].filter((v) => typeof v === 'string' && v).join(', ');
const longEnough = (text: string) => text.trim().length >= 2; // the server refuses shorter searches

export function CityField({ ref, saved, query, error, onQuery, onPick }: Props) {
  const [results, setResults] = useState<City[] | null>(null); // null = no answer yet
  const [selected, setSelected] = useState<City | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const seq = useRef(0); // only the newest search may write
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const inputRef = useRef<HTMLInputElement>(null);

  // Drops the pending search and any answer still on its way.
  function cancel() {
    clearTimeout(timer.current);
    seq.current++;
    setBusy(false);
  }

  useEffect(
    () => () => {
      clearTimeout(timer.current);
      seq.current++;
    },
    [],
  );

  // An answer from the server starts the field again, without a remount that would drop the focus.
  useEffect(() => {
    cancel();
    setResults(null);
    setSelected(null);
    setMessage(null);
    setOpen(false);
  }, [saved]);

  async function search(text: string) {
    const mine = ++seq.current;
    setBusy(true);
    try {
      const list = await searchCities(text.trim());
      if (mine !== seq.current) return;
      setResults(
        Array.isArray(list) ? list.filter((c) => c && typeof c.name === 'string' && Number.isFinite(c.lat) && Number.isFinite(c.lon)) : [],
      );
    } catch (err) {
      if (mine !== seq.current) return;
      setOpen(false);
      setMessage(['failed', errorText(err)]);
    } finally {
      if (mine === seq.current) setBusy(false);
    }
  }

  useImperativeHandle(ref, () => ({
    focusSearch() {
      inputRef.current?.focus();
      if (!longEnough(query)) return;
      cancel();
      setMessage(null);
      setOpen(true);
      void search(query);
    },
  }));

  // The shown results stay until the new ones arrive, so the list does not blink at every key.
  function typeCity(text: string) {
    cancel();
    setSelected(null);
    setMessage(null);
    onQuery(text);
    if (longEnough(text)) {
      setResults((r) => (r?.length ? r : null)); // an old "No city found." does not belong to the new text
      setBusy(true);
      timer.current = setTimeout(() => void search(text), DEBOUNCE_MS);
    } else {
      setResults(null);
    }
  }

  function choose(c: City) {
    cancel();
    setSelected(c);
    setMessage(null);
    onPick({ city: c.name, lat: c.lat, lon: c.lon });
  }

  const Icon = busy ? LoaderCircle : Search;

  return (
    <div className="space-y-2">
      <Label htmlFor="city">City</Label>
      <Autocomplete.Root
        items={results ?? []}
        filter={null}
        autoHighlight
        itemToStringValue={(c: City) => c.name}
        value={query}
        onValueChange={(text, { reason }) => {
          if (reason === 'input-change' || reason === 'input-clear') typeCity(text); // a chosen item goes through choose()
        }}
        open={open && longEnough(query)}
        onOpenChange={setOpen}
      >
        <div className="relative">
          <Icon
            aria-hidden="true"
            className={`pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground ${busy ? 'animate-spin' : ''}`}
          />
          <Autocomplete.Input
            id="city"
            ref={inputRef}
            render={<Input className="pl-9" />}
            maxLength={100}
            spellCheck={false}
            aria-invalid={error ? true : undefined}
            aria-describedby={ids('city-hint', 'city-status', error && 'err-weather')}
          />
        </div>
        <Autocomplete.Portal>
          <Autocomplete.Positioner sideOffset={4} className="isolate z-50 outline-none">
            <Autocomplete.Popup className="max-h-[min(20rem,var(--available-height))] w-(--anchor-width) overflow-y-auto rounded-lg bg-popover p-1 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10">
              <Autocomplete.Status className="text-muted-foreground">
                {results === null ? (
                  <span className="block px-3 py-2.5">Searching...</span>
                ) : (
                  results.length === 0 && <span className="block px-3 py-2.5">No city found.</span>
                )}
              </Autocomplete.Status>
              <Autocomplete.List>
                {(c: City) => (
                  <Autocomplete.Item
                    key={`${c.lat},${c.lon},${fullName(c)}`}
                    value={c}
                    onClick={() => choose(c)}
                    className="flex min-h-11 cursor-default items-center rounded-md px-3 py-2 outline-none select-none data-highlighted:bg-accent data-highlighted:text-accent-foreground"
                  >
                    {fullName(c)}
                  </Autocomplete.Item>
                )}
              </Autocomplete.List>
            </Autocomplete.Popup>
          </Autocomplete.Positioner>
        </Autocomplete.Portal>
      </Autocomplete.Root>
      <p id="city-hint" className="text-sm text-muted-foreground">
        {selected ? 'Selected: ' + fullName(selected) + '.' : 'Type a name and choose a result.'}
      </p>
      <div id="city-status">
        <Live message={message} />
      </div>
      {error && (
        <p id="err-weather" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
