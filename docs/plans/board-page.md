# Board page

Goal: see the board's state, change its settings and write to Tha from the web page, without using the voice. Builds on step 4.

## Decisions

Chosen by the user:

- **A "Board" tab in the web page**, not commands over USB. Reason: it stays useful after the tests.
- **The page can wake the board.**
- **It shows the board's data** and changes volume and brightness.

Proposed here:

- **The board keeps one HTTP request waiting on the server** (long polling). Reason: the WebSocket is open only during a conversation, and today the board asks for `/xiaozhi/status` every 30 seconds. The same request now carries the board's data to the server and commands back, so no second connection is needed.
- **Written text is a question like any other.** It skips only the speech recognition: commands, model, dashboards, history and voice stay the same.
- **Live data and commands stay in memory.** They are out of date after a restart, and the board sends them again within seconds.
- **A command that is not picked up in 15 seconds is dropped**, so the board never wakes by itself later.

## Page

A new tab, "Board", between Status and Settings. With more than one paired board, a select chooses which one.

| Part | Content |
|---|---|
| State | connected or not, in a conversation or asleep, battery, Wi-Fi signal, firmware version, timer |
| Controls | volume 0-100, brightness 10-100, "Wake up", "Sleep", "Stop ringing", "Show weather", "Show clock", "Show AI usage", "Show board status", "Close dashboard" |
| Write to Tha | text up to 500 characters, "Send", and the latest exchange below |

- The page asks for new data every 2 seconds, only while the tab is open and visible.
- A slider sends its value when released. While it is in use, new data does not move it.
- With the board not connected, controls are disabled and a line says why. "Stop ringing" is enabled only while the timer rings.
- Brightness stops at 10, so the screen never becomes black.

## Protocol

### Board to server

`POST /xiaozhi/status` on port 8001, with the board's token like today. `GET` stays for boards with the older firmware.

```json
{"volume": 70, "brightness": 100, "battery": 80, "rssi": -55, "firmware": "2.6.1", "timer": 540, "ringing": false}
```

`timer` is the seconds left, `0` when the time is over, `null` with no timer. The server saves the data, waits up to 8 seconds for a command and answers:

```json
{"llm": "ok", "commands": {"volume": 30, "wake": true}}
```

- `dashboard` opens a view without a spoken answer, also while Tha sleeps. The page sends only the name; the server adds the weather data of the saved city, or answers 503 `weather_unavailable`.
- Keys of `commands`: `volume`, `brightness`, `wake`, `sleep`, `stop_ringing`, `dashboard`. Two values for the same key: the last wins. `wake` and `sleep` remove each other.
- 8 seconds is less than the 10 that Docker gives the server to stop.
- The board sends the next request half a second after each good answer, and 5 seconds after a failure or while it is not paired. Two failures in a row show the disconnected face, instead of one: requests are more frequent now, and one lost request must not close a conversation.
- The board's HTTP timeout is 15 seconds.
- For the waiting request the server does this with no `await` in between: clear the event, look for commands, wait only if there are none. It reads the configuration before it takes the commands, so a database error does not lose them.
- A newer request of the same board frees the older one, which gets no commands. A request freed because the board was removed writes nothing.

### Page to server

All behind the login, on `127.0.0.1:8000`.

| Route | Does |
|---|---|
| `GET /api/boards` | as today, plus `live`: the data above with `awake`, or `null` if the board is not connected |
| `POST /api/boards/{id}/command` | body with one or more of the keys above; 204 |
| `POST /api/boards/{id}/message` | body `{"text": "..."}`; 204 |

An unknown board gives 404 `not_found`; a board that is not connected gives 409 `board_offline`. A board is connected if a request of it is waiting or its last data is less than 25 seconds old. An open WebSocket is not enough: a board with the older firmware could not receive the commands. It only sets `awake`.

## Server

- `app/live.py`, new, imports nothing from the app. For each device: last report and its time, commands with their time, the text with its time, an `asyncio.Event` for the waiting request, and the open `Session`.
- `boards.py`: the `POST` route. Removing or pairing again a board clears its live data and frees the waiting request. The WebSocket route records the session: the newest one wins, and a session that ends removes only itself.
- `session.py`: `ask(text)`, and `_run_turn` / `_answer` accept text instead of audio.

| When the text arrives | What happens |
|---|---|
| Board asleep | the text waits, `wake` is sent; the first `listen start` takes the text |
| Listening | the turn starts at once |
| Thinking | that turn is cancelled, the new one starts |
| Speaking | the text waits and the answer is cut; the board sends `listen start`, which takes the text |
| Between the end of an answer and `listen start` | the text waits for `listen start` |

- `ask`, `listen start` and abort hold the same `asyncio.Lock`, because `ask` runs in the task of the web request. `ask` starts the turn and does not wait for it.
- Every time a text waits, `wake` is queued too, after the cut. The board ignores it unless it is idle.
- In realtime mode no `listen start` arrives after an answer, so the text starts at once there.
- `listen start` with a waiting text does not say the missing key phrase first: the turn itself says it if the question needs the model.

## Board

- `ServerCheckTask` sends the report and applies the commands in the main task with `Application::Schedule`.
- `wake`: `ToggleChatState()`, only when idle, checked in the main task. It starts listening, as BOOT does.
- `sleep`: closes the dashboard, then `ThaDisplay::Sleep()`.
- `stop_ringing`: the same as BOOT while it rings.
- Volume and brightness are saved on the board. Today the board always starts at 100% brightness: it now starts with the saved value, 100 if there is none.
- After a restart, xiaozhi changes a volume of 0 to 10.

## Security

- Commands reach only a board that sent a valid token. The page needs the login, and the API refuses other origins, as today.
- The report is untrusted: types and ranges are checked, texts are at most 32 characters and shown as text.
- The text is not logged.

## Tasks

1. `live.py`, `boards.py`, `session.py`, `api.py`, with tests.
2. The page.
3. The board, in the branch `feat/step4-firmware`: it uses the timer that is there.
4. Browser check, then `docs/voice-server.md`, `docs/firmware.md` and the README, then the real board.

The server is updated before the board: the new firmware on an older server shows the disconnected face.

## Tests

- pytest: a report without a token is refused; bad values are refused; a command frees the waiting request; no command answers after the wait; last value wins; `wake` and `sleep`; an old command is dropped; offline gives 409; a command sent between two requests is delivered by the next one; a session that ends does not remove a newer one; removing a board frees the request and clears its data; every row of the text table; a waiting text older than 15 seconds is dropped; text with a missing key; text together with `listen start` and with abort; manual and realtime modes.
- Browser: every control, offline, more than one board, narrow screen, dark theme.
- Board: every control while asleep, listening and speaking; server stopped and started again.

## Out of scope

Commands over USB, a live view of the screen, setting a timer with a button, reaching the page from another device.
