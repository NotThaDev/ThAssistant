# Step 1: "Tha" voice server

Goal: a PC client sends a WAV and gets back Tha's spoken answer plus the tool calls. No board needed.

## Roadmap
1. **Voice server + Postgres** (this plan)
2. Web page: login, provider/model, API key, chat history, usage, warning when the key is missing
3. Firmware: audio, connection, NPC
4. Tools and dashboards on the board
5. "Ehi Tha" wake word (fixed, not configurable)

## Decisions
- One Python 3.13 process: FastAPI + uvicorn. It serves the WebSocket now, the web page in step 2 and the OTA endpoint in step 3.
- Native xiaozhi protocol, binary v1: raw Opus frames. Board to server 16 kHz mono 60 ms, server to board 24 kHz mono 60 ms.
- MCP: legacy `2024-11-05` flow (`initialize`, `tools/list`, `tools/call`). The board is the MCP server, we are the client.
- Opus and resampling through PyAV, already a faster-whisper dependency (tested on arm64 with raw 60 ms packets). The decoder always outputs 48 kHz, so resample to 16 kHz. Encoder uses `application=voip`.
- VAD: the Silero model bundled with faster-whisper (`faster_whisper.vad`), with `min_silence_duration_ms=800` (default is 2000).
- STT gets only the parts with speech and is skipped when VAD finds none: on silence Whisper invents sentences such as "Sottotitoli e revisione a cura di QTSS".
- LLM: `openai` client with a configurable `base_url`. Defaults to Groq, `openai/gpt-oss-120b`.
- Config: DB value first, then `.env`. The API key is encrypted in the DB (Fernet, `SECRET_KEY` in `.env`).
- Persistent memory: every message goes to Postgres, tool results included. The model gets roughly the last 20 messages of the device, trimmed so the first one is always a `user` message: a tool call separated from its result makes the API return 400.
- The server is published on `127.0.0.1` only and Postgres is not published. WebSocket requests carrying an `Origin` header are rejected, because a web page open in the browser can reach localhost. Device token and LAN exposure: step 3.
- Tha speaks English by default (Kokoro `am_michael`) and Italian (`im_nicola`) with the DB setting `language`. The setting selects voice, answers, fixed phrases and alerts. The user can speak either language: Whisper picks the more likely of the two, sharing one encoder pass between detection and transcription.
- The first sentence decides how long the user waits: the prompt asks for a short one, and a long one is cut at a comma.
- Kokoro replaced Piper after listening tests: one engine covers both languages. The user wants to come back to the choice of voice later.

## Files (all under `server/`)
| File | Content |
|---|---|
| `docker-compose.yml` | `server` and `db` (postgres) services, `pgdata` and `models` volumes, DB healthcheck |
| `Dockerfile`, `requirements.txt` | python 3.13-slim image, pinned versions |
| `.env.example` | every variable, no secrets |
| `app/config.py` | reads env; `get_llm_config()` = DB, then env |
| `app/db.py` | async psycopg, `CREATE TABLE IF NOT EXISTS`, encryption |
| `app/audio.py` | Opus encode/decode, resampling, end-of-utterance detection |
| `app/stt.py`, `app/tts.py` | faster-whisper and Kokoro |
| `app/texts.py` | everything Tha says or shows, in English and Italian |
| `app/llm.py` | LLM + tool loop, typed errors |
| `app/mcp.py` | MCP client towards the device |
| `app/weather.py` | server-side `get_weather` tool (Open-Meteo) |
| `app/session.py` | WebSocket session and pipeline |
| `app/main.py` | FastAPI: `/xiaozhi/v1/` (WebSocket), `/health` |
| `client/test_client.py` | fake board: sends a WAV, saves the answer, prints the tool calls |
| `tests/` | pytest |

## DB schema
- `settings(key text primary key, value text not null)`; keys: `language`, `llm_base_url`, `llm_model`, `llm_api_key` (encrypted)
- `messages(id bigserial, device_id text, role text, content text null, tool_calls jsonb null, tool_call_id text null, created_at timestamptz default now())`
- `llm_usage(id bigserial, created_at, model text, prompt_tokens int, completion_tokens int, remaining_requests int null)`; `remaining_requests` comes from the `x-ratelimit-remaining-requests` header

## `.env` variables
`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `SECRET_KEY`, `POSTGRES_PASSWORD`, `WEATHER_CITY`, `WEATHER_LAT`, `WEATHER_LON`

`.env.example` includes the command that generates `SECRET_KEY` (a Fernet key).

## Flow of one utterance
1. The client opens the WebSocket and sends `hello`. The server replies with `transport: "websocket"`, `session_id` and 24 kHz audio, `frame_duration: 60`.
2. In the background the server runs `initialize` and `tools/list`, following `nextCursor`, with integer ids. If this fails, voice still works without device tools.
3. `listen start`: the server buffers audio. The end of the utterance depends on the mode:
   - `auto` and `realtime`: 800 ms of silence after speech
   - `manual`: only `listen stop`
   - always: 30 s maximum
4. From the end of the utterance, incoming audio is dropped. Listening resumes:
   - in `auto`: on the next `listen start`
   - in `realtime`: after `tts stop`
   - after an empty transcript: immediately, because the board is still listening and sends no new `listen start`
5. STT, then `stt` is sent with the text.
6. LLM with the device tools plus `get_weather`, 3 rounds maximum. MCP names containing dots (`self.x.y`) become `self_x_y` for the OpenAI API, with a reverse map. A JSON-RPC error becomes the tool result.
7. `tts start`, then for each sentence `sentence_start` and its Opus frames, then `tts stop`. The board drops audio outside `tts start`/`tts stop`.
8. Frames are paced in real time: one every 60 ms, 5 ahead, on a single clock for the whole answer. The board queue holds 20 frames, its startup buffer 8.
9. `abort` stops TTS and pipeline and **always** gets a `tts stop`: without it the board stays in the speaking state.
10. No speech for 60 s: the server closes the WebSocket and the board goes back to standby.

### Concurrency
- A single socket reader. The pipeline is a separate, cancellable task, otherwise waiting for an MCP reply blocks reading that same reply.
- Socket writes are guarded by a lock. Timeouts: 5 s for MCP calls, 20 s for the LLM.
- STT, TTS and VAD block: `asyncio.to_thread`, with one lock per model.

## Errors
Cases: missing key, rejected key (401), rate limit (429), network or timeout.

- Alert: `{"type":"alert","status":"Error","message":"...","emotion":"error"}`, with the texts in the current language.
- The board resets face and message every time it starts listening. So the session remembers the error and sends the alert again after each `listen start`, until an answer succeeds.
- Fixed phrase spoken by Kokoro, without the LLM, inside `tts start`/`tts stop`. With a missing key it is spoken once per session: in `auto` the board goes straight back to listening, which would loop forever.
- Step 3 draws the error face on `emotion=error`. If the server is unreachable the board shows "disconnected".
- `/health` reports `db` and `llm` (`ok` or `missing_key`): step 2 uses it for the warning.
- API keys never reach the logs.

## Fake tools in the test client
`show_face(emotion)`, `show_dashboard(name)`, `set_timer(seconds)`, `cancel_timer()`. The client publishes them through `tools/list`, prints the calls and answers ok.

The client must behave like the real board, otherwise it hides bugs:
- sends audio paced at 60 ms, with trailing silence
- sends a new `listen start` after `tts stop`
- drops audio outside `tts start`/`tts stop`
- fails if the simulated queue exceeds 20 frames

## Tasks
1. **Feasibility**: done during validation for arm64 installation, Opus through PyAV and imports.
2. **Base**: Dockerfile, compose, `.env.example`, `.gitignore`, `config.py`, `db.py`, `/health`, download of Whisper and Kokoro into the `models` volume.
3. **Audio, STT, TTS**.
4. **LLM, MCP, weather**.
5. **WebSocket session + test client**.
6. **Verification**.

## Tests
- pytest: Opus round trip, end of utterance, DB over env priority, encryption, tool name map, LLM loop with a fake LLM, one case per error, `abort`, empty transcript, silence, history window with tool calls, `Origin` rejection.
- Real run with Docker, real Groq and Italian WAVs generated with `say -v Alice` on macOS:
  1. "Ciao, come ti chiami?": spoken answer that names Tha
  2. "Che tempo fa?": `get_weather` and `show_dashboard("meteo")`, with the data spoken
  3. "Metti un timer di cinque minuti": `set_timer(300)`
  4. "Annulla il timer": `cancel_timer`
  5. Restart the containers, then ask about the earlier conversation: Tha remembers
  6. No key: alert after each `listen start`, error phrase only once, `/health` = `missing_key`
- Measure the time from end of utterance to first audio.

## Out of scope
Web page, OTA endpoint, device token, LLM streaming, voice barge-in, long-term memory beyond the last 20 messages.
