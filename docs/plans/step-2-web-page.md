# Step 2: web page

Goal: configure Tha from the browser and see history, usage and warnings. Builds on step 1.

## Decisions
- Served by the existing FastAPI process at `/`. Static HTML, CSS and plain JavaScript in `server/web/`: no framework, no build step, no new dependency. Reason: four tabs of forms and lists do not need one, and FastAPI is already the backend, so Nuxt's server side would go unused. If the page outgrows this, the first option is Vue with Vite, built to static files.
- UI in English. Light and dark theme following the system setting, with no switch. Colors and logo from the `styles` skill, defined once as CSS variables. System font stack, so nothing is loaded from outside.
- Error, warning and success always have an icon and text next to the color.
- Login with a single password, `ADMIN_PASSWORD` in `.env`. If it is empty, login is disabled and the page says how to set it.
- Still published on `127.0.0.1` only. LAN exposure stays in step 3.
- The wake word is not configurable.

## Pages (one page: login screen, then four tabs)
**Login** is the only thing shown without a valid session: logo, password field, "Sign in" button. There is no sign-up: Tha has one user. The page finds out by calling `GET /api/status` on load: 401 shows the login. A 401 on any later call brings the login back with "Session expired", and signing in returns to the same tab. "Sign out" is visible on every tab.

| Login case | API | Message |
|---|---|---|
| wrong password | 401 | "Wrong password" |
| too many attempts | 429 | "Too many attempts, try again in a minute" |
| `ADMIN_PASSWORD` empty | 503, code `login_disabled` | how to set it in `.env` |
| `SECRET_KEY` missing or invalid | 503, code `bad_secret_key` | how to set it in `.env` |

| Tab | Content |
|---|---|
| **Status** | DB, LLM key, time of the latest answer; warning when the key is missing or unreadable |
| **Settings** | language, provider, model, API key, weather city |
| **History** | conversations, newest first, with the tools used; "load older". Each device has its own conversation, so a device menu appears when there are two or more |
| **Usage** | requests and tokens today and in the last 30 days, estimated cost, requests left today |

A warning banner is visible on every tab when there is no usable API key.

## Settings
- **Language**: English (default) or Italian. It selects both the voice and the language of the answers. Applied from the next question.
- **Provider**: preset list, plus "Custom" with a free base URL. A preset only fills in base URL and recommended models.

| Preset | Base URL | Models |
|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b`, `openai/gpt-oss-20b` |
| Claude | `https://api.anthropic.com/v1/` | `claude-haiku-5-5` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | free text |
| Ollama | `http://host.docker.internal:11434/v1` | free text |
| Custom | free text | free text |

  Ollama needs no key: the server sends a dummy one, since `llm.py` raises `MissingKey` without it. On Linux, compose needs `extra_hosts: host.docker.internal:host-gateway` and Ollama must listen beyond loopback (`OLLAMA_HOST`).

  Only Groq is marked as tested. The others are marked "not tested yet" until someone runs them with a real key.
- **Model**: a dropdown filled from the provider's `GET /models`, so it stays up to date and also works for Gemini and Ollama. Recommended models come first, and "Other…" allows a typed name when the list cannot be loaded. The list can include models that are not for chat, such as Groq's transcription ones. Loading it costs no LLM request and never changes the chosen model.
  It reloads when the settings load or are saved, when the provider or base URL changes, when a key is typed, and on "Refresh list". After a provider or URL change a typed key is not sent by itself, because it may belong to the previous provider.
- **API key**: write-only. While a key is in use the empty field shows dots as a placeholder; they are not the key. The API returns only whether a key exists, where it comes from (`db`, `env`, `none`, or `unreadable` when `SECRET_KEY` changed) and its last 4 characters. An unreadable key is reported, not silently replaced by the `.env` one. Keys must be printable ASCII without spaces.
- **Changing the base URL without typing a new key deletes the stored key**, in the same transaction: a key must never be sent to a different provider. The page says so before saving. The `.env` key is still used only for the `.env` base URL. Base URLs are compared after removing the trailing slash, through one helper. The URL is always saved together with the key, so a later change of `.env` cannot pair them wrongly.
- "Remove key" goes back to the `.env` key.
- "Test connection" calls `GET {base_url}/models` with the values in the form, saved or not. It costs no LLM request. For Claude it also sends the required `anthropic-version` header. With an empty key field, the stored or `.env` key is sent only if the URL in the form is the one that key belongs to; otherwise no key is sent. Results: ok, key rejected (401, 403, and 400 for Gemini), unreachable, model not in the list (ignoring a `models/` prefix or `:latest` suffix).
- **"Run full test"** checks that Tha works with the **saved** settings; it is disabled while the form has unsaved changes. The four checks run independently, so one failure does not hide the others, each with its own timeout. Each row shows ok, warning or failed, with the reason and the time taken.

  | Check | How |
  |---|---|
  | Database | a read |
  | LLM | a short question through `run_turn`, with a harmless test tool. Warning if the model answers without calling the tool |
  | Weather | the forecast for the saved city, or the `.env` one |
  | Voice | one sentence synthesized in the saved language, not played. Fails if the audio is empty |

  It normally costs two LLM requests, three at most, not counting network retries. The page says so next to the button, and it starts only on click. The requests count in Usage, but the question is not saved in History. One run at a time: a second one gets 409. Speech recognition is not covered, since it needs a recording.
- **Weather city**: the field shows the current city. To change it, type another name and search through Open-Meteo geocoding, asked in Italian because it matches both Italian and English names, then pick a result; a typed name alone is not saved, because it has no coordinates. Name, latitude and longitude are saved together. Without a DB value, `.env` is used.

## API
All under `/api`, JSON, session cookie required except for `login`.

| Method and path | Purpose |
|---|---|
| `POST /api/login`, `POST /api/logout` | session |
| `GET /api/status` | DB, where the key comes from, time of the latest answer. Answers even when the DB is down |
| `GET /api/settings`, `PUT /api/settings` | read and save; only the sections sent are changed |
| `POST /api/models` | models listed by the provider in the form. POST, so a typed key is never in a URL |
| `POST /api/settings/test` | test connection, with the values in the form |
| `POST /api/test` | full test of the saved settings: one result per check, 200 even when a check fails |
| `GET /api/cities?q=` | city search |
| `GET /api/devices` | known devices |
| `GET /api/history?device=&before=&limit=50` | turns of one device, newest first, `limit` clamped to 100 |
| `GET /api/usage` | totals, last 30 days by day, remaining requests |

History is paged by turn, one question with its tools and answer, so a page never splits a tool exchange. Tool calls and results are paired by `tool_call_id`.

If the DB or the city search is down, the API answers 503 and the page shows it. The full test is the exception: it reports the DB as a failed row. FastAPI's `/docs`, `/redoc` and `/openapi.json` are disabled. `/health` stays public and unchanged.

## Security
- Allowed hosts: `localhost` and `127.0.0.1` (plus `server` for the test client), on every route. This blocks DNS rebinding, which an `Origin` = `Host` check alone does not. Step 3 adds the LAN name.
- Password compared with `hmac.compare_digest`, on UTF-8 bytes. An invalid or missing `SECRET_KEY` gives a clear login error, not a crash. After 5 failures in a minute, login answers 429.
- Session cookie: Fernet token (`SECRET_KEY`) valid 30 days, `HttpOnly`, `SameSite=Strict`, `Path=/`. It contains a digest of the password, so changing the password ends every session. No `Secure` flag while the page is plain HTTP: to revisit with LAN exposure.
- Every request that changes something must have an `Origin` whose host and port equal `Host`; a missing `Origin` is refused too, 403. The device WebSocket keeps rejecting any `Origin`.
- Headers: `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'` (so no inline styles or scripts), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api`.
- History is rendered with `textContent` only: transcripts and model answers are untrusted text.
- The key never appears in responses, logs or error messages. FastAPI's default 422 echoes the input, so a custom handler returns only field names. Provider errors are logged by exception type only.
- Base URL: `http` or `https` only, without user info, query or fragment. Redirects are not followed when testing a connection, so the key does not leave the chosen host.

## Data
- New `settings` keys: `language` (added with the voice change), `weather_city`, `weather_lat`, `weather_lon`.
- `db.py`: `save_settings(values: dict[str, str | None])` in one transaction, `None` deletes, the key is encrypted; `get_settings(keys)` reads several values with one query, so a turn never mixes an old URL with a new key, and city and coordinates stay consistent; `get_turns(...)`, `get_usage()`, `get_devices()`.
- "Today" follows Europe/Rome in the totals. The requests left come from the most recent row for the current model, only if it is from the last 24 hours, and only for providers that send that header (Groq).
- `llm_usage` has no provider column: add `base_url text null` with `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, so the same model name on two providers is not mixed.
- Estimated cost: price table in code for the preset models with a published price; anything else shows "unknown", never 0. On the free Groq plan the figure is what it would cost, and the label says so.

## Files (under `server/`)
| File | Content |
|---|---|
| `app/auth.py` | login, cookie, `Origin` check |
| `app/api.py` | the routes above |
| `app/providers.py` | presets and prices |
| `app/selftest.py` | the four checks of the full test |
| `app/db.py`, `app/config.py`, `app/weather.py`, `app/session.py`, `app/llm.py`, `app/main.py` | extended |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | copy `web/`, `extra_hosts`, `ADMIN_PASSWORD` |
| `web/index.html`, `web/app.js`, `web/style.css`, `web/logo.svg` | the page |
| `tests/test_api.py` | API and security tests |

## Tasks
1. DB, config, weather from the DB.
2. Auth and API with tests.
3. Page.
4. Verification.

## Tests
- pytest: login ok, wrong, blocked after 5, disabled without password, invalid `SECRET_KEY`; cookie rejected after a password change or when tampered with; every route 401 without a cookie; 403 with a foreign or missing `Origin`; unknown `Host` refused; key never in any response or log; base URL change deletes the key; DB over `.env`; connection test for ok, 401, Gemini's 400, timeout, redirect, and that a foreign URL with an empty key field receives no key; model list sorted and without duplicates, malformed entries, key refused, no key to a foreign URL; full test: all ok, each check failing alone while the others still report, DB down, tool not called, usage recorded, nothing in history, 409 on a second run; unreadable key reported; 422 without the submitted value; history paging that never splits a tool exchange; usage totals with no rows, unknown price, stale remaining value.
- Browser, at desktop and phone width:
  1. login, wrong password, logout; an expired session brings back the login, then the same tab
  2. no key: banner visible; add a key: banner gone without a reload
  3. switch to Italian, ask through the test client: the answer is in Italian; switch back: English
  4. change the city: the weather answer names it
  5. history shows the conversation with its tools; a message containing `<img onerror>` is shown as text
  6. usage grows after a question
  7. keyboard only: every control reachable, visible focus
  8. light and dark theme, readable at both widths
  9. model list: pick a model, type one with "Other…", refused key, provider change
  10. full test: four green rows; with a wrong saved key only the LLM row fails

## Out of scope
Sign-up and several users, deleting history, choosing among more voices, editing the system prompt, HTTPS, firmware settings.
