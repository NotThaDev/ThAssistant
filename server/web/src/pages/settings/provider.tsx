import { useEffect, useRef, useState } from 'react';
import { Info } from '@/components/info';
import { LoadingButton } from '@/components/loading-button';
import { Live, MessageText } from '@/components/message';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { useApp } from '@/App';
import { unencrypted } from '@/lib/access';
import { errorText } from '@/lib/api';
import type { Message } from '@/lib/message';
import { testConnection, type Settings } from '@/lib/settings';
import {
  CONNECTION_TEXT,
  OTHER,
  deletesSavedKey,
  keyText,
  modelGroups,
  normalizeUrl,
  providerFor,
  type Form,
} from '@/lib/settings-form';

export type Listing = { models: string[]; loading: boolean; message: Message | null; fact: string };

type Props = {
  saved: Settings | null;
  form: Form;
  fieldErrors: Record<string, string>;
  listing: Listing;
  removing: boolean;
  onEdit: (patch: Partial<Form>, ...fields: string[]) => void;
  onLoadModels: (url: string, apiKey?: string, announce?: boolean) => void;
  onRemoveKey: () => void;
};

const ids = (...xs: Array<string | false | null | undefined>) => xs.filter(Boolean).join(' ') || undefined;

export function ProviderFields({ saved, form, fieldErrors, listing, removing, onEdit, onLoadModels, onRemoveKey }: Props) {
  const { snack } = useApp();
  const presets = saved?.presets ?? [];
  const [customPick, setCustomPick] = useState(false); // Custom keeps the address, so the select stays on Custom
  const [other, setOther] = useState(false);
  const [testing, setTesting] = useState(false);
  const [connection, setConnection] = useState<Message | null>(null);
  const lastUrl = useRef(normalizeUrl(form.base_url)); // address of the last model list, so blur loads only a change
  const lastKey = useRef(''); // same for the typed key

  // Each answer from the server starts the form again. Not a remount: that would drop the focus after a save with Enter.
  useEffect(() => {
    setCustomPick(false);
    setOther(false);
    lastUrl.current = normalizeUrl(saved?.llm.base_url ?? '');
    lastKey.current = '';
  }, [saved]);

  const shown = customPick ? 'custom' : providerFor(form.base_url, presets);
  const preset = presets.find((p) => p.id === shown) ?? null;
  const needsKey = !(preset && preset.needs_key === false);

  function chooseProvider(id: string) {
    if (id === 'custom') {
      setCustomPick(true);
      return;
    }
    const next = presets.find((p) => p.id === id);
    if (!next) return;
    setCustomPick(false);
    setOther(false);
    onEdit({ base_url: next.base_url, model: next.models[0] ?? '' }, 'llm.base_url', 'llm.model');
    lastUrl.current = normalizeUrl(next.base_url);
    onLoadModels(next.base_url); // without the typed key: it may belong to the previous provider
  }

  function typeUrl(value: string) {
    onEdit({ base_url: value }, 'llm.base_url');
    if (providerFor(value, presets) !== 'custom') setCustomPick(false);
  }

  // Native change semantics: loads when the address was changed and the field is left or Enter is pressed.
  function leaveUrl() {
    const url = normalizeUrl(form.base_url);
    if (url === lastUrl.current) return;
    lastUrl.current = url;
    onLoadModels(url);
  }

  function chooseModel(value: string) {
    if (value === OTHER) {
      setOther(true);
      onEdit({ model: '' }, 'llm.model');
      return;
    }
    setOther(false);
    onEdit({ model: value }, 'llm.model');
  }

  function leaveKey() {
    const key = form.api_key.trim();
    if (!key || key === lastKey.current) return;
    lastKey.current = key;
    onLoadModels(form.base_url, key);
  }

  function refresh() {
    const key = form.api_key.trim();
    lastUrl.current = normalizeUrl(form.base_url);
    if (key) lastKey.current = key;
    onLoadModels(form.base_url, key || undefined, true);
  }

  async function runTest() {
    const key = form.api_key.trim();
    setTesting(true);
    setConnection(null);
    try {
      const r = await testConnection({ base_url: normalizeUrl(form.base_url), model: form.model.trim(), ...(key ? { api_key: key } : {}) });
      const kind = r.result === 'ok' ? 'ok' : r.result === 'model_not_found' ? 'warning' : 'failed';
      let text = CONNECTION_TEXT[r.result] || 'Unknown result.';
      if (r.key_sent === false && needsKey) text += ' No key was sent.';
      if (kind === 'ok') snack(text);
      else setConnection([kind, text]);
    } catch (err) {
      setConnection(['failed', errorText(err)]);
    } finally {
      setTesting(false);
    }
  }

  const source = saved ? saved.llm.key.source : null;
  const hasKey = source === 'db' || source === 'env';
  const otherUrl = normalizeUrl(form.base_url) !== normalizeUrl(saved?.llm.base_url ?? '');
  let status: Message = ['', ''];
  if (saved) {
    status = keyText(saved.llm.key.source, saved.llm.key.last4);
    if (!needsKey) status = ['info', 'Not needed for this provider'];
    else if (hasKey && otherUrl) status = ['info', 'Enter the key for this provider'];
  }
  const [statusKind, statusText] = status;
  const keyFact = statusKind ? '' : statusText; // a plain fact goes behind the info icon
  const warn = saved !== null && deletesSavedKey(form, saved);

  const chosen = other ? OTHER : form.model;
  const groups = modelGroups(chosen, preset?.models ?? [], listing.models);

  return (
    <div className="grid items-start gap-4 md:grid-cols-2">
      <div className="space-y-2">
        <Label htmlFor="provider">Provider</Label>
        <NativeSelect id="provider" className="w-full" value={shown} onChange={(e) => chooseProvider(e.target.value)}>
          {presets.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name + (p.tested ? '' : ' (not tested yet)')}
            </option>
          ))}
          <option value="custom">Custom</option>
        </NativeSelect>
      </div>

      <div className="space-y-2">
        <Label htmlFor="base-url">Base URL</Label>
        <Input
          id="base-url"
          type="text"
          inputMode="url"
          autoCapitalize="off"
          autoComplete="off"
          spellCheck={false}
          value={form.base_url}
          aria-invalid={fieldErrors['llm.base_url'] ? true : undefined}
          aria-describedby={ids(fieldErrors['llm.base_url'] && 'err-base-url')}
          onChange={(e) => typeUrl(e.target.value)}
          onBlur={leaveUrl}
          onKeyDown={(e) => {
            if (e.key === 'Enter') leaveUrl(); // the form still submits: no preventDefault
          }}
        />
        {fieldErrors['llm.base_url'] && (
          <p id="err-base-url" className="text-sm text-destructive">
            {fieldErrors['llm.base_url']}
          </p>
        )}
      </div>

      <div className="min-w-0 space-y-2">
        <div className="flex min-h-4 items-center gap-2">
          <Label htmlFor="model">Model</Label>
          <Info id="model-tip" label="About the model" text={listing.fact} />
        </div>
        <div className="flex gap-2">
          <NativeSelect
            id="model"
            className="min-w-0 flex-1"
            value={chosen}
            aria-invalid={fieldErrors['llm.model'] ? true : undefined}
            aria-describedby={ids(listing.fact && 'model-tip', 'model-status', fieldErrors['llm.model'] && 'err-model')}
            onChange={(e) => chooseModel(e.target.value)}
          >
            {!chosen && <option value="">Choose a model</option>}
            {groups.extra && <option value={groups.extra}>{groups.extra}</option>}
            {groups.recommended.length > 0 && (
              <optgroup label="Recommended">
                {groups.recommended.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </optgroup>
            )}
            {groups.others.length > 0 && (
              <optgroup label="From the provider">
                {groups.others.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </optgroup>
            )}
            <option value={OTHER}>Other…</option>
          </NativeSelect>
          <LoadingButton type="button" variant="outline" className="shrink-0" loading={listing.loading} loadingLabel="Loading models" onClick={refresh}>
            Refresh list
          </LoadingButton>
        </div>
        {other && (
          <div className="space-y-2">
            <Label htmlFor="model-name">Model name</Label>
            <Input
              id="model-name"
              type="text"
              autoFocus
              autoCapitalize="off"
              autoComplete="off"
              spellCheck={false}
              value={form.model}
              aria-invalid={fieldErrors['llm.model'] ? true : undefined}
              aria-describedby={ids(fieldErrors['llm.model'] && 'err-model')}
              onChange={(e) => onEdit({ model: e.target.value }, 'llm.model')}
            />
          </div>
        )}
        <div id="model-status">
          <Live message={listing.message} />
        </div>
        {fieldErrors['llm.model'] && (
          <p id="err-model" className="text-sm text-destructive">
            {fieldErrors['llm.model']}
          </p>
        )}
      </div>

      <div className="min-w-0 space-y-2">
        <div className="flex min-h-4 items-center gap-2">
          <Label htmlFor="api-key">API key</Label>
          <Info id="key-tip" label="About the API key" text={keyFact} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Input
            id="api-key"
            type="password"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            className="min-w-40 flex-1"
            placeholder={saved && needsKey && hasKey && !otherUrl ? '••••••••••••' : ''} // dots: a key is in use; the key itself never reaches the page
            value={form.api_key}
            aria-invalid={fieldErrors['llm.api_key'] ? true : undefined}
            aria-describedby={ids(keyFact && 'key-tip', 'key-status', fieldErrors['llm.api_key'] && 'err-api-key')}
            onChange={(e) => onEdit({ api_key: e.target.value }, 'llm.api_key')}
            onBlur={leaveKey}
            onKeyDown={(e) => {
              if (e.key === 'Enter') leaveKey(); // the form still submits
            }}
          />
          {(source === 'db' || source === 'unreadable') && (
            <Button type="button" variant="outline" disabled={removing} onClick={onRemoveKey}>
              Remove saved key
            </Button>
          )}
        </div>
        <div id="key-status">
          <Live message={statusKind ? [statusKind, statusText] : null} />
        </div>
        {unencrypted(window.location) && (
          <p>
            <MessageText kind="warning">Not encrypted: type the key on the computer that runs Tha instead.</MessageText>
          </p>
        )}
        {fieldErrors['llm.api_key'] && (
          <p id="err-api-key" className="text-sm text-destructive">
            {fieldErrors['llm.api_key']}
          </p>
        )}
        <Live message={warn ? ['warning', 'Saving this address deletes the saved key, so it is never sent to another provider.'] : null} />
      </div>

      <div className="space-y-3 border-t border-border pt-4 md:col-span-2">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <h3 className="text-sm font-medium">Check the connection</h3>
            <p className="text-sm text-muted-foreground">Tests the base URL, model and key in the form. Sends no question to the model.</p>
          </div>
          <Button type="button" variant="outline" className="w-fit shrink-0" disabled={testing} onClick={() => void runTest()}>
            Test connection
          </Button>
        </div>
        <Live message={connection} />
      </div>
    </div>
  );
}
