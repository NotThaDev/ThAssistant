import { useEffect, useImperativeHandle, useRef, useState, type KeyboardEvent, type Ref } from 'react';
import { Live } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { errorText } from '@/lib/api';
import type { Message } from '@/lib/message';
import { searchCities, type City, type Settings, type WeatherCity } from '@/lib/settings';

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

export function CityField({ ref, saved, query, error, onQuery, onPick }: Props) {
  const [results, setResults] = useState<City[]>([]);
  const [selected, setSelected] = useState<City | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0); // only the newest search may write
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(
    () => () => {
      seq.current++;
    },
    [],
  );

  // An answer from the server starts the field again, without a remount that would drop the focus.
  useEffect(() => {
    seq.current++;
    setBusy(false);
    setResults([]);
    setSelected(null);
    setMessage(null);
  }, [saved]);

  async function search() {
    const q = query.trim();
    if (q.length < 2 || q.length > 100) {
      setMessage(['failed', 'Enter 2 to 100 characters.']);
      return;
    }
    const mine = ++seq.current;
    setBusy(true);
    try {
      const list = await searchCities(q);
      if (mine !== seq.current) return;
      const items = Array.isArray(list) ? list.filter((c) => c && typeof c.name === 'string' && Number.isFinite(c.lat) && Number.isFinite(c.lon)) : [];
      setResults(items);
      setMessage(items.length ? ['info', 'Choose a city.'] : ['warning', 'No city found.']);
    } catch (err) {
      if (mine === seq.current) setMessage(['failed', errorText(err)]);
    } finally {
      if (mine === seq.current) setBusy(false);
    }
  }

  useImperativeHandle(ref, () => ({
    focusSearch() {
      inputRef.current?.focus();
      void search();
    },
  }));

  // Typing makes the old results and any pending answer wrong: the pending answer is dropped here.
  function typeCity(text: string) {
    seq.current++;
    setBusy(false);
    setResults([]);
    setSelected(null);
    setMessage(null);
    onQuery(text);
  }

  function choose(c: City, label: string) {
    setSelected(c);
    setMessage(['info', 'Selected: ' + label + '. Save to apply.']);
    onPick({ city: c.name, lat: c.lat, lon: c.lon });
  }

  // Enter searches here; it must not submit the settings form.
  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    void search();
  }

  return (
    <div className="space-y-2">
      <Label htmlFor="city">City</Label>
      <div className="flex gap-2">
        <Input
          id="city"
          ref={inputRef}
          type="text"
          autoComplete="off"
          spellCheck={false}
          className="flex-1"
          value={query}
          aria-invalid={error ? true : undefined}
          aria-describedby={ids('city-hint', 'city-status', error && 'err-weather')}
          onChange={(e) => typeCity(e.target.value)}
          onKeyDown={onKey}
        />
        <Button type="button" variant="outline" disabled={busy} onClick={() => void search()}>
          Search
        </Button>
      </div>
      <p id="city-hint" className="text-sm text-muted-foreground">
        To change it, type another name, press Search and choose a result.
      </p>
      <div id="city-status">
        <Live message={message} />
      </div>
      {results.length > 0 && (
        <ul className="space-y-2">
          {results.map((c, i) => {
            const label = [c.name, c.region, c.country].filter((v) => typeof v === 'string' && v).join(', ');
            return (
              <li key={i}>
                <Button
                  type="button"
                  variant="outline"
                  className="h-auto w-full justify-start py-2 text-left whitespace-normal"
                  aria-pressed={selected === c}
                  onClick={() => choose(c, label)}
                >
                  {label}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      {error && (
        <p id="err-weather" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
