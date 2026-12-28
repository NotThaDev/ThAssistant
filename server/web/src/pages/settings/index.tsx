import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { useBlocker } from 'react-router';
import { useApp } from '@/App';
import { ConfirmDialog } from '@/components/confirm';
import { Live } from '@/components/message';
import { Loading, SettingsSkeleton } from '@/components/skeletons';
import { LoadingButton } from '@/components/loading-button';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { ApiFailure, errorText } from '@/lib/api';
import type { Message } from '@/lib/message';
import { getSettings, listModels, saveSettings, type Settings, type SettingsUpdate, type WeatherCity } from '@/lib/settings';
import { buildUpdate, cityTyped, deletesSavedKey, FIELD_ERRORS, isDirty, normalizeUrl, type Form } from '@/lib/settings-form';
import { BoardsSection } from './boards';
import { CityField, type CityHandle } from './city';
import { ProviderFields, type Listing } from './provider';
import { Section } from './section';

const EMPTY: Form = { language: 'en', speech_language: 'auto', base_url: '', model: '', api_key: '', city: '' };
const NO_LIST: Listing = { models: [], loading: false, message: null, fact: '' };

export function SettingsPage() {
  const { refreshStatus, snack } = useApp();
  const [saved, setSaved] = useState<Settings | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [picked, setPicked] = useState<WeatherCity | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saveMessage, setSaveMessage] = useState<Message | null>(null);
  const [saving, setSaving] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [dialog, setDialog] = useState<'delete-key' | 'remove-key' | null>(null);
  const [listing, setListing] = useState<Listing>(NO_LIST);
  const loadSeq = useRef(0);
  const modelSeq = useRef(0);
  const listedUrl = useRef(''); // address the list belongs to: the list stays while it is loaded again
  const cityRef = useRef<CityHandle>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const barRef = useRef<HTMLDivElement>(null);

  const loadModels = useCallback(
    async (url: string, apiKey?: string, announce = false) => {
      const mine = ++modelSeq.current; // the newest request wins
      const base = normalizeUrl(url);
      if (!base) {
        listedUrl.current = '';
        setListing(NO_LIST);
        return;
      }
      const same = base === listedUrl.current;
      listedUrl.current = base;
      setListing((l) => ({ models: same ? l.models : [], loading: true, message: null, fact: '' }));
      try {
        const r = await listModels(apiKey ? { base_url: base, api_key: apiKey } : { base_url: base });
        if (mine !== modelSeq.current) return;
        const models = Array.isArray(r.models) ? r.models.filter((m): m is string => typeof m === 'string') : [];
        let message: Message | null = null;
        let fact = '';
        if (r.result === 'ok' && models.length) {
          fact = models.length + ' models from the provider';
          if (announce) snack(fact);
        } else if (r.result === 'ok') {
          message = ['info', 'The provider lists no models. Choose Other… and type the name.'];
        } else if (r.result === 'key_rejected') {
          message = ['warning', r.key_sent ? 'The provider rejected the key.' : "Enter the API key to load the provider's models."];
        } else {
          message = ['warning', 'Cannot load the list. Choose Other… to type a name.'];
        }
        setListing({ models, loading: false, message, fact });
      } catch (err) {
        if (mine === modelSeq.current) setListing((l) => ({ ...l, loading: false, message: ['failed', errorText(err)], fact: '' }));
      }
    },
    [snack],
  );

  const applySaved = useCallback(
    (data: Settings) => {
      setSaved(data);
      setForm({
        language: data.language,
        speech_language: data.speech_language,
        base_url: data.llm.base_url,
        model: data.llm.model,
        api_key: '',
        city: data.weather.city,
      });
      setPicked(null);
      setFieldErrors({});
      setSaveMessage(null);
      void loadModels(data.llm.base_url);
    },
    [loadModels],
  );

  const loadSettings = useCallback(async () => {
    const mine = ++loadSeq.current;
    try {
      const data = await getSettings();
      if (mine === loadSeq.current) applySaved(data);
    } catch (err) {
      if (mine !== loadSeq.current) return;
      setSaveMessage(['failed', errorText(err)]);
      setLoadFailed(true);
    }
  }, [applySaved]);

  useEffect(() => {
    void loadSettings();
    return () => {
      loadSeq.current++; // answers after unmount must not write
      modelSeq.current++;
    };
  }, [loadSettings]);

  // Any edit clears the save message and the errors of the fields it touches.
  function edit(patch: Partial<Form>, ...fields: string[]) {
    setForm((f) => ({ ...f, ...patch }));
    setSaveMessage(null);
    if (fields.length) setFieldErrors((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !fields.includes(k))));
  }

  function typeCity(text: string) {
    setPicked(null);
    edit({ city: text }, 'weather', 'weather.city');
  }

  function pickCity(pick: WeatherCity) {
    setPicked(pick);
    edit({ city: pick.city }, 'weather', 'weather.city');
  }

  const dirty = saved !== null && isDirty(form, saved, picked);
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname);

  async function doSave(update: SettingsUpdate) {
    setSaving(true);
    setFieldErrors({});
    try {
      const data = await saveSettings(update);
      if (barRef.current?.contains(document.activeElement)) titleRef.current?.focus(); // the Save button leaves with the bar
      applySaved(data);
      snack('Saved');
      refreshStatus().catch(() => {});
    } catch (err) {
      if (err instanceof ApiFailure && err.status === 422) {
        const known = err.fields.filter((f) => Object.hasOwn(FIELD_ERRORS, f));
        setFieldErrors(Object.fromEntries(known.map((f) => [f, FIELD_ERRORS[f]])));
        setSaveMessage(['failed', known.length ? 'Check the highlighted fields.' : 'Some fields are not valid.']);
      } else {
        setSaveMessage(['failed', errorText(err)]);
      }
    } finally {
      setSaving(false);
    }
  }

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!saved) return;
    if (cityTyped(form, saved, picked)) {
      // A name alone has no coordinates: show the matches instead of saving a guess.
      setFieldErrors((errs) => ({ ...errs, weather: FIELD_ERRORS.weather }));
      setSaveMessage(['failed', 'Not saved. Choose the city from the results first.']);
      cityRef.current?.focusSearch();
      return;
    }
    const update = buildUpdate(form, saved, picked);
    if (!Object.keys(update).length) return;
    if (deletesSavedKey(form, saved)) {
      setDialog('delete-key');
      return;
    }
    void doSave(update);
  }

  function discard() {
    if (!saved) return;
    applySaved({ ...saved });
    titleRef.current?.focus(); // the Discard button leaves with the bar
  }

  function retry() {
    setLoadFailed(false);
    setSaveMessage(null);
    void loadSettings();
  }

  async function removeKey() {
    if (!saved) return;
    setRemoving(true);
    try {
      const data = await saveSettings({ llm: { base_url: saved.llm.base_url, model: saved.llm.model, api_key: null } });
      applySaved(data);
      snack('Saved key removed');
      refreshStatus().catch(() => {});
    } catch (err) {
      setSaveMessage(['failed', errorText(err)]);
    } finally {
      setRemoving(false);
    }
  }

  const fe = fieldErrors;
  const loading = saved === null && !loadFailed;
  const barShown = saved !== null && (dirty || saving || saveMessage !== null);

  return (
    <>
      <h1 ref={titleRef} tabIndex={-1} className="text-2xl font-semibold outline-none">
        Settings
      </h1>
      <Loading active={loading}>
        <SettingsSkeleton />
      </Loading>
      {saved === null && loadFailed && (
        <div className="space-y-3">
          <Live message={saveMessage} />
          <Button type="button" variant="outline" onClick={retry}>
            Try again
          </Button>
        </div>
      )}
      <div className="space-y-4">
        {saved !== null && (
          <form id="settings-form" noValidate className="space-y-4" onSubmit={onSubmit}>
            <Section title="General" description="The language Tha speaks and the one you speak.">
              <div className="grid items-start gap-4 md:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="language">Tha's language</Label>
                  <NativeSelect
                    id="language"
                    className="w-full"
                    value={form.language}
                    aria-invalid={fe.language ? true : undefined}
                    aria-describedby={fe.language ? 'language-hint err-language' : 'language-hint'}
                    onChange={(e) => edit({ language: e.target.value }, 'language')}
                  >
                    <option value="en">English</option>
                    <option value="it">Italian</option>
                  </NativeSelect>
                  <p id="language-hint" className="text-sm text-muted-foreground">
                    Voice and answers. Used from the next question.
                  </p>
                  {fe.language && (
                    <p id="err-language" className="text-sm text-destructive">
                      {fe.language}
                    </p>
                  )}
                </div>
                <div className="space-y-2">
                  <Label htmlFor="speech-language">Language you speak</Label>
                  <NativeSelect
                    id="speech-language"
                    className="w-full"
                    value={form.speech_language}
                    aria-invalid={fe.speech_language ? true : undefined}
                    aria-describedby={fe.speech_language ? 'speech-language-hint err-speech-language' : 'speech-language-hint'}
                    onChange={(e) => edit({ speech_language: e.target.value }, 'speech_language')}
                  >
                    <option value="auto">Automatic</option>
                    <option value="it">Italian</option>
                    <option value="en">English</option>
                  </NativeSelect>
                  <p id="speech-language-hint" className="text-sm text-muted-foreground">
                    Tha understands you better if you choose one, but only in that language. Automatic guesses it for each sentence.
                  </p>
                  {fe.speech_language && (
                    <p id="err-speech-language" className="text-sm text-destructive">
                      {fe.speech_language}
                    </p>
                  )}
                </div>
              </div>
            </Section>

            <Section title="Language model" description="The provider and model that answer your questions.">
              <ProviderFields
                saved={saved}
                form={form}
                fieldErrors={fe}
                listing={listing}
                removing={removing}
                onEdit={edit}
                onLoadModels={(url, key, announce) => void loadModels(url, key, announce)}
                onRemoveKey={() => setDialog('remove-key')}
              />
            </Section>

            <Section title="Weather city" description="Used when you ask about the weather.">
              <CityField
                ref={cityRef}
                saved={saved}
                query={form.city}
                error={fe.weather ?? fe['weather.city']}
                onQuery={typeCity}
                onPick={pickCity}
              />
            </Section>
          </form>
        )}
        <BoardsSection />
      </div>

      <div
        ref={barRef}
        className={
          barShown
            ? 'sticky bottom-20 z-10 mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-3 shadow-md md:bottom-4'
            : undefined
        }
      >
        <div className="min-w-0 flex-1">
          {dirty && !saveMessage && <p className="text-sm text-muted-foreground">Unsaved changes</p>}
          <Live message={saved ? saveMessage : null} />
        </div>
        {(dirty || saving) && (
          <div className="flex shrink-0 gap-2">
            <Button type="button" variant="outline" disabled={saving} onClick={discard}>
              Discard
            </Button>
            <LoadingButton type="submit" form="settings-form" loading={saving} loadingLabel="Saving">
              Save
            </LoadingButton>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={blocker.state === 'blocked'}
        title="Leave without saving?"
        description="Unsaved changes in the form will be lost."
        confirmLabel="Leave"
        cancelLabel="Stay"
        onConfirm={() => {
          if (blocker.state === 'blocked') blocker.proceed();
        }}
        onCancel={() => {
          if (blocker.state === 'blocked') blocker.reset(); // after proceed the state is no longer blocked
        }}
      />
      <ConfirmDialog
        open={dialog === 'delete-key'}
        title="Delete the saved key?"
        description="Saving this address deletes the saved key, so it is never sent to another provider."
        confirmLabel="Save and delete the key"
        onConfirm={() => {
          setDialog(null);
          if (saved) void doSave(buildUpdate(form, saved, picked));
        }}
        onCancel={() => setDialog(null)}
      />
      <ConfirmDialog
        open={dialog === 'remove-key'}
        title="Remove the saved API key?"
        description={'Tha then uses the key from .env, if any.' + (dirty ? ' Unsaved changes in the form will be lost.' : '')}
        confirmLabel="Remove key"
        onConfirm={() => {
          setDialog(null);
          void removeKey();
        }}
        onCancel={() => setDialog(null)}
      />
    </>
  );
}
