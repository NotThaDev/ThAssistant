# How the voice server works

The server turns a recorded question into a spoken answer. The board only captures sound, plays sound and shows things: everything else happens here. To install it, see [Setup](../README.md#setup).

## One question, step by step

```mermaid
sequenceDiagram
    participant D as Board or test client
    participant S as Server
    participant L as LLM provider
    D->>S: hello
    S-->>D: hello
    S->>D: which tools do you have?
    D-->>S: show_face, show_dashboard, timers
    D->>S: listen start, then audio every 60 ms
    Note over S: 0.8 s of silence: the question is over
    S->>D: emotion "thinking"
    Note over S: Parakeet: audio to text
    S->>L: question, recent messages, tools
    L-->>S: call get_weather
    S->>D: show_dashboard("meteo", data)
    S->>L: tool result
    L-->>S: answer
    Note over S: Kokoro: text to audio
    S->>D: tts start, audio, tts stop
```

1. **Listening.** Audio arrives as Opus packets. A voice detector (Silero) notices when the user starts and stops speaking. The limit is 30 seconds per question. After 10 seconds without a question, counted from the end of the answer, the server closes the conversation, and the board waits for the wake word again. A noise without words does not restart the 10 seconds.
2. **Speech to text.** Parakeet gets only the parts with speech, and writes down what was said. It recognizes the language by itself, separately from the language Tha answers in, and cannot be told which one to expect.
3. **Thinking.** Simple commands are answered without the model. Weather: any question about the weather, in Italian or English (e.g. "che tempo fa", "meteo", "piove", "will it rain", "quanti gradi ci sono"), for one day up to 14 days from now ("domani", "venerdì", "il 30", "on the 30th"), in any city (the city after "a", "in", "per", "for"; without one, the saved city). Time and sleep ("go to sleep", "vai a dormire", "buonanotte") match inside a sentence of up to 6 extra words, so "senti, che ore sono?" works, but "go to sleep and wake me at seven" goes to the model. Timers are set and cancelled when the whole sentence is about that, with a length in digits or words ("metti un timer di un'ora e mezza", "set a 5 minute timer", "ferma il timer"). Volume and brightness are set to a value ("volume al 50", "maximum brightness") or moved by 10 points ("alza il volume", "turn down the brightness"), with the whole sentence; moving down stops at 10, so Tha can still be heard and seen. Faces ("make a happy face" / "fai la faccia felice": happy, sad, surprised, angry, neutral) must be the whole sentence. An optional "ehi thavis", "thavis", "jarvis" or "tha" can come first. If the sentence is not a command and starts with one word and a stop, or with two like "Hey babies.", the rest is tried alone: it is often the wake word misheard ("Degis. Luminosità all'80%"). A dashboard asked for by name ("meteo dashboard", "mostra l'orologio", "show me the timer") or closed ("chiudi il meteo", "close the dashboard") must be the whole sentence too. Anything else goes to the model: it receives the question, up to 6 recent messages and the list of tools. It can call tools, then answers. At most three requests per question, 10 seconds each, no retries.
4. **Speaking.** The answer is spoken one sentence at a time, so the first words play while the rest is being prepared. A first sentence of more than 30 characters is cut at a comma, so that the voice starts sooner. Packets are sent in real time, because the board can queue only 20.

If the user interrupts, the board sends `abort`: the server drops the answer and always replies `tts stop`, otherwise the board would stay in the speaking state.

## Where the code is

| File in `server/app/` | Job |
|---|---|
| `serve.py` | Opens the ports (8000, 8001, 8080, 443) and sends each request to the right application, by port |
| `access.py` | Who can open the web page: checks the Cloudflare token, gets and renews the certificate with lego, keeps the state |
| `main.py` | Port 8000: web page, `/health`, WebSocket for the test client |
| `boards.py` | Port 8001: pairing, tokens and the WebSocket for boards |
| `session.py` | One connected board: the flow above, interruptions, errors |
| `live.py` | What the boards reported and the commands waiting for them, in memory |
| `audio.py` | Opus, resampling, end of the question |
| `stt.py`, `tts.py` | Parakeet and Kokoro |
| `download.py` | Downloads the speech models and checks their hashes |
| `llm.py` | Requests to the model and the tool loop |
| `mcp.py` | Asks the board for its tools and calls them |
| `intents.py`, `durations.py` | Questions answered without the model, lengths of time in words |
| `weather.py` | `get_weather`, the only tool that runs on the server |
| `texts.py` | Everything Tha says on its own, in both languages |
| `config.py`, `db.py` | Settings and PostgreSQL |
| `auth.py`, `api.py` | Sign-in and the API behind the web page |
| `providers.py` | Provider presets, prices and usage totals |

The web page is in `server/web/`: React and TypeScript, built by Vite to static files. The Docker build runs its tests and stops on a type error. During [local development](../README.md#develop-without-rebuilding-the-image) Vite serves it on port 5173.

| Folder in `server/web/src/` | Content |
|---|---|
| `pages/` | One file for each address, such as `/board`; Settings is a folder |
| `components/` | Parts used by more than one page; `ui/` holds the ones made by shadcn, with our colors and sizes |
| `lib/` | Types and calls to the API, one file for each topic, and the rules of the settings form, with their tests |

Only `lib/` calls the server: after a change to the API, update the file of that topic. The server returns the page for any address it does not know outside `/api`, so `/board` can be opened directly.

The Content Security Policy blocks `<style>` tags added by scripts. Some libraries add them, so after adding a component look for violations in the browser console, on the page served by Docker: Vite does not send the policy.

## Tools

The board tells the server which tools it has when it connects, so a new tool in the firmware needs no change here. This uses MCP, a standard way to describe and call tools. The test client provides six tools with the names of the board, and prints each call.

## Dashboards

The server opens and closes the dashboards on the board with `self.show_dashboard`. If the board has no such tool or does not answer, the spoken answer arrives anyway.

| Question | Dashboard |
|---|---|
| Weather | `meteo`, with the same data as the spoken answer; closed if there is no data |
| Time | `orologio` |
| "Mostra il timer", "show the timer" | `timer`; if none is running, Tha says so |
| Thanks, bye, volume, brightness, or nothing understood | no change |
| Anything else, or a request to close it | `none`, which closes it. The model can then open another one |

The weather data (city, day and date, condition, temperatures, chance of rain) goes in the `data` argument, as JSON text in Tha's language. `seconds` closes the dashboard by itself: 30 when it only goes with an answer ("che ore sono", "che tempo fa"), nothing when the user asks for the dashboard by name ("mostrami l'ora", "meteo dashboard") or opens it from the web page. Then it stays until the user closes it or asks something else. Only the server fills these two arguments: the model does not see them. If the model calls `get_weather` and `show_dashboard` together, Open-Meteo is asked once.

## Board page

The **Board** page of the web app shows the state of a paired board, changes its volume and brightness, opens the weather, the clock, the AI usage and the board status, wakes it, puts it to sleep, stops a ringing timer, and sends it written questions. A written question skips only the speech recognition. Like the Status page, it says what Tha is doing: **Waiting** for the wake word, **Listening**, **Thinking** or **Speaking**. It asks the server every second.

The WebSocket is open only during a conversation, so the page reaches the board in another way:

1. The board sends its data with `POST /xiaozhi/status` on port 8001 (443 with an encrypted connection), with its token.
2. The server keeps the request waiting for up to 8 seconds, and answers as soon as the page has a command: `{"llm": "ok", "commands": {"volume": 30}}`.
3. The board applies the commands and asks again.

| Command | Value |
|---|---|
| `volume` | 0 to 100 |
| `brightness` | 10 to 100 |
| `wake`, `sleep`, `stop_ringing` | `true` |
| `dashboard` | `name` (`meteo`, `orologio`, `consumi`, `stato` or `none`) and, except for the clock and `none`, `data`: the same as `show_dashboard`. Tha says nothing |

A command or a text that the board does not pick up in 15 seconds is dropped. The page shows the board as not connected 25 seconds after its last request. All this is kept in memory, in `live.py`.

`GET /xiaozhi/status`, without data and commands, still works for a board with an older firmware. Update the server before the board: the new firmware needs the `POST`.

## Status page

The **Status** page updates by itself, and a badge says whether it is live. It shows the database, the API key, the latest answer and, for each paired board, what Tha is doing, battery, estimated power, memory, Wi-Fi, chip temperature, network, uptime and the reason of the last restart. The charts cover the last 5 minutes. A copy goes to the `boards` table at most every 30 seconds, so they survive a restart, and a board that is off still shows its last data.

1. The page opens `GET /api/status/stream` and keeps it open. The server writes the whole state in it every second, as Server-Sent Events. A page in a hidden tab closes it.
2. While at least one page is open, the server holds the board's `POST /xiaozhi/status` for 1.5 seconds instead of 8, so the board sends new values about every 2 seconds.

**Firmware updates.** The report also has `firmware` (our version) and `assets`, the SHA-256 of the fonts, images and wake word in flash: empty while the board starts, missing in a firmware that cannot update over Wi-Fi. "Update" in the page sends the command `update` with the path `/xiaozhi/firmware/<ticket>`. The ticket is random, valid once and for 10 minutes, because the download code of the board sends no token. The board sends no reports while it downloads: a report in the middle means that the download failed. How to use it: [Update over Wi-Fi](firmware.md#update-over-wi-fi).

The board's report has optional fields: `charging`, `usb`, `uptime`, `reset_reason`, `heap_free`, `heap_min`, `heap_total`, `temperature`, `ssid` and `ip`. An older firmware does not send them, and the page shows `—`. A value that is not valid is ignored, because refusing the report would make the board look disconnected. The network name and address are not stored or logged.

The board has no charging pin. `usb` says for certain that a computer is connected, but does not see a wall charger or a power bank. "Charging" is estimated from the battery readings: it can be late, and is wrong when the battery is almost full. The memory is the internal RAM, without the PSRAM.

## What is stored

| Table | Content |
|---|---|
| `messages` | Every question, answer and tool call, by device. This is Tha's memory |
| `boards` | Paired boards: ids, a hash of the token, last connection |
| `settings` | Values that win over `.env`. The API key and the Cloudflare token are encrypted with `SECRET_KEY`. The password chosen in the web page is a scrypt hash, and `ADMIN_PASSWORD` in `.env` wins over it |
| `llm_usage` | Tokens of each request and, if the provider reports it, requests left |

Audio is never stored.

## Ports

| Port | Open to | Answers to | Encrypted |
|---|---|---|---|
| 8000 | this computer only | the web page, `/health`, the voice WebSocket of the test client (no token) | Not needed |
| 8001 | the home network | boards only; everything else is 404 | No |
| 8080 | the home network, only while the page is visible | the web page with the password; in Cloudflare mode it only redirects to HTTPS | No |
| 443 | the home network, only in Cloudflare mode | the web page and the board routes | Yes |

Who can open the web page, and what each choice exposes: [README](../README.md#who-can-open-the-web-page).

- The port decides the rules, never the `Host` header.
- The voice WebSocket of 8000 has no token, and answers only there.
- `/xiaozhi/*` goes to the board routes on 443, and on 8080 while the page is visible. A board with an `https://` address uses 443, checks the certificate and keeps one connection open for its status reports; the others use 8001: see [Encrypted connection](firmware.md#encrypted-connection).
- The page has two session cookies: one for HTTP and one for HTTPS. A cookie from HTTP does not open HTTPS.
- The certificate and its key are in the volume `certs`, readable only by the server. The token is encrypted in the database.
- [lego](https://go-acme.github.io/lego/) gets the certificate. The server runs it again every 12 hours, and it renews the certificate only when it is due.
- Each kind of access has its own port, because Docker opens ports when it starts and the page cannot change them.

### Pairing a board

1. An unknown board asks port 8001 for its settings and gets a 6-digit code, valid for 10 minutes.
2. You type the code in **Settings → Boards** on the web page.
3. The board asks again and gets its own token, only once. From then on every connection needs that token.

Removing a board from the page closes its connection and makes its token useless. The database keeps only a hash of the token, so a lost token cannot be read back: remove the board and pair it again.

## Which API key is used

```mermaid
flowchart TB
    A{"Key in the database?"} -->|yes| B["Use it"]
    A -->|no| C{"Provider is the one in .env?"}
    C -->|yes| D["Use the key in .env"]
    C -->|no| E["No key: error"]
```

The key in `.env` is never sent to a different provider. A saved key that can no longer be read, because `SECRET_KEY` changed, is reported as unreadable and not replaced by the one in `.env`. Ollama needs no key.

## When something goes wrong

The board gets an alert, which will become the error face, and Tha says what happened. The alert is sent again each time the board starts listening, until an answer works. The last model error is kept in memory per device, so a reconnected board gets it too.

| Problem | Tha says |
|---|---|
| No key | "I don't have an AI key yet. Add one in the settings." Said once per connection |
| Key rejected | "The AI key is not valid." |
| Too many requests | "I've reached the request limit. Please try again later." |
| Provider unreachable | "I can't reach the AI service." |
| Anything else | "Something went wrong. Please try again." |

## Useful commands

Run them from `server/`.

Follow the logs. After each question a line shows how long each part took; the words are not logged:

```bash
docker compose logs -f server
```

Run all the tests. They use a fake model, so they cost no requests:

```bash
docker compose build server && docker compose run --rm -T server sh tests/run.sh
```

To run one file, use `docker compose run --rm -T server pytest -q -p no:cacheprovider tests/test_session.py`.

GitHub Actions builds the image and runs the same tests on every pull request and on `main` ([ci.yml](../.github/workflows/ci.yml)), except the one that calls the real weather service.

Test and build the web page without Docker (needs Node):

```bash
cd web && npm ci && npm test && npm run build
```

## Current limits

- Traffic between board and server is not encrypted: someone already on the home network could read the voice and the token.
- Parakeet can mishear a word, often the last vowel ("mostre il timer"): the direct commands accept the endings seen so far. In the last test, on 30 real Italian recordings, 25 sentences were written down perfectly and all 20 commands were recognized. A short question takes about 0.2 seconds with 4 cores of a recent Mac, and the model about 1.1 GB of memory. Measurements: [answer-speed.md](plans/answer-speed.md).
- Parakeet knows 25 languages, so it can take a short or unclear sentence for another one. It may only write Latin letters, unless nothing would be left.
- Tha remembers recent messages, not everything ever said.
