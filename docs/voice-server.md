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
    Note over S: Whisper: audio to text
    S->>L: question, recent messages, tools
    L-->>S: call show_dashboard and get_weather
    S->>D: show_dashboard("meteo")
    S->>L: tool results
    L-->>S: answer
    Note over S: Kokoro: text to audio
    S->>D: tts start, audio, tts stop
```

1. **Listening.** Audio arrives as Opus packets. A voice detector (Silero) notices when the user starts and stops speaking. The limit is 30 seconds per question.
2. **Speech to text.** Whisper gets only the parts with speech, because on silence it invents sentences. It understands English and Italian.
3. **Thinking.** The model receives the question, up to 20 recent messages and the list of tools. It can call tools, then answers. At most three requests per question.
4. **Speaking.** The answer is spoken one sentence at a time, so the first words play while the rest is being prepared. Packets are sent in real time, because the board can queue only 20.

If the user interrupts, the board sends `abort`: the server drops the answer and always replies `tts stop`, otherwise the board would stay in the speaking state.

## Where the code is

| File in `server/app/` | Job |
|---|---|
| `main.py` | Starts everything, `/health`, WebSocket entry point |
| `session.py` | One connected board: the flow above, interruptions, errors |
| `audio.py` | Opus, resampling, end of the question |
| `stt.py`, `tts.py` | Whisper and Kokoro |
| `llm.py` | Requests to the model and the tool loop |
| `mcp.py` | Asks the board for its tools and calls them |
| `weather.py` | `get_weather`, the only tool that runs on the server |
| `texts.py` | Everything Tha says on its own, in both languages |
| `config.py`, `db.py` | Settings and PostgreSQL |
| `auth.py`, `api.py` | Sign-in and the API behind the web page |
| `providers.py` | Provider presets, prices and usage totals |

The web page is in `server/web/`: HTML, CSS and TypeScript, without a framework. The Docker build compiles `app.ts` to `app.js` and stops on a type error. After a change to the API, update the types at the top of `app.ts`.

## Tools

The board tells the server which tools it has when it connects, so a new tool in the firmware needs no change here. This uses MCP, a standard way to describe and call tools. Until the firmware exists, the test client provides the four tools and prints each call.

## What is stored

| Table | Content |
|---|---|
| `messages` | Every question, answer and tool call, by device. This is Tha's memory |
| `settings` | Values that win over `.env`. The API key is encrypted with `SECRET_KEY` |
| `llm_usage` | Tokens of each request and, if the provider reports it, requests left |

Audio is never stored.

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

The board gets an alert, which will become the error face, and Tha says what happened. The alert is sent again each time the board starts listening, until an answer works.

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

Run the tests. They use a fake model, so they cost no requests:

```bash
docker compose run --rm -T server pytest -q -p no:cacheprovider
```

GitHub Actions builds the image and runs the same tests on every pull request and on `main` ([ci.yml](../.github/workflows/ci.yml)), except the one that calls the real weather service.

Check the types of the web page without Docker (needs Node):

```bash
cd web && npm ci && npx tsc --noEmit
```

## Current limits

- The port is open only on this computer, because boards are not authenticated yet.
- Speech is recognized with the `small` Whisper model, which can mishear short or unclear sentences.
- Tha remembers recent messages, not everything ever said.
