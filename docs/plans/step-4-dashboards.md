# Step 4: tools and dashboards

Goal: ask for the weather, the time or a timer, and see it on the board next to a small Tha. A timer rings on the board even when the server is off. Builds on step 3.

## Decisions

Chosen by the user:

- **The server sends the weather data** together with the request to open the dashboard. Reason: one source, so the voice and the screen give the same numbers.
- **A timer rings until BOOT or "Jarvis"**, and stops by itself after 1 minute.
- **One timer at a time.** Asking for a second one gets an answer that says one is already running.
- **A dashboard asked for by name stays open** until the user asks to close it or asks another question. One that only goes with an answer ("che ore sono", "che tempo fa") closes after 30 seconds. Changed after the first test on the board: at first all of them stayed open.
- **A dashboard also opens when the user asks for it by name**, for example "meteo dashboard" or "show the weather dashboard".

Proposed here:

- **The clock follows the same rule as the weather**, and opens when the user asks what time it is.
- **Only `show_dashboard("none")` or another dashboard closes one.** Tha falls asleep 2 minutes after the last interaction, and sleeping never closes it: the small Tha sleeps next to it. "Thanks" and "bye" leave it open too, because they are not questions. "Go to sleep" closes it: the server sends `none`.
- **The server opens the weather by itself** each time it reads the weather, for local answers and for the model. Reason: local answers do not use the model, and a model can forget the second call.
- **The board writes no words of its own on a dashboard**, only numbers and drawings. The words (city, day, condition) come from the server in Tha's language.
- **The weather shows the day and the date next to the city** ("Domani 28/12"), so tomorrow is never taken for today.
- **A running timer is always visible.** Its dashboard comes back when another one closes. When something else fills the screen, the remaining time is at the top center.
- **Some problems win over dashboards**, because their text must be readable. Disconnected, the pairing code and the Wi-Fi setup always use the full screen. A missing key or a model error covers the timer view, but not the weather and the clock: these work without a key, and would never be visible. The covered view comes back afterwards.
- **"Jarvis" stops the ring and also starts listening**, as it always does. BOOT and a touch only stop the ring.
- **The ring uses a sound already in the firmware**, repeated with a pause, so "Jarvis" can be heard in the silence. The user chooses the sound on the board.
- **Simple timer requests work without the model** ("metti un timer di 30 secondi", "ferma il timer"). Any other sentence about timers goes to it. Changed after the first test on the board: at first all of them went to the model.

## Screens

Display 320×240. The battery stays in the top corner; the small clock is only on the full face.

| View | Tha | Rest of the screen |
|---|---|---|
| Face (`none`) | full size, as today | nothing |
| Weather (`meteo`) | small, top left | city and day, drawing, temperature, condition, high and low, chance of rain |
| Clock (`orologio`) | small, center | large `HH:MM` and the date as `DD/MM/YYYY` |
| Timer (`timer`) | small, center | large countdown, `MM:SS` or `H:MM:SS`, and a bar that empties |
| Timer ringing | small, center, happy | `00:00` that blinks, and a bell |

- The small face is the same drawing with another scale and origin, so every state keeps working. It moves between the two places in about 450 ms.
- Weather drawings: sun, moon, sun with cloud, cloud, fog, rain, snow, storm. They are LVGL shapes, updated only when the data changes, so the 40 ms face timer does not redraw them.
- For tomorrow there is no current temperature: the high takes its place.
- Text uses the font already on the board, which has the accented letters of Italian. Large numbers need `CONFIG_LV_FONT_MONTSERRAT_48`, added in `config.json`. The app uses 2.7 MB of 3.9 MB.
- A mock-up, `docs/assets/dashboard-mockup.html`, comes before the firmware code. The user approves it.

## Flow

```mermaid
sequenceDiagram
    participant U as User
    participant B as Board
    participant S as Server
    participant W as Open-Meteo
    U->>B: "Che tempo fa?"
    B->>S: voice
    S->>W: forecast
    W-->>S: data
    S->>B: show_dashboard("meteo", data)
    S-->>B: spoken answer with the same data
    Note over B: the weather stays open
    U->>B: another question
    S->>B: show_dashboard("none")
```

### Tools on the board

| Tool | Arguments | Result |
|---|---|---|
| `self.show_dashboard` | `name`: `meteo`, `orologio`, `timer` or `none`; `data`: JSON text, empty by default | error for an unknown name, for `meteo` with missing or invalid data, for `timer` with no timer |
| `self.set_timer` | `seconds`: 1 to 86400 | opens the timer view; error with the remaining time if one is running |
| `self.cancel_timer` | none | closes the timer view; error if none is running |

xiaozhi runs each tool in the main task and returns the error text to the server, which already passes it to the model.

`data` for the weather, at most 200 characters for each text; the board cuts longer lines with dots:

```json
{"city": "Forlì", "day": "Oggi 26/12", "text": "Pioggia leggera", "icon": "rain",
 "temp": 12, "max": 15, "min": 8, "rain": 70}
```

`temp` is `null` for tomorrow. `rain` is `null` if Open-Meteo has no value. An unknown `icon` draws nothing.

### On the server

- `weather.forecast()` also asks for `is_day`, and returns `icona` from the weather code and `is_day`.
- `Session._show(name, data=None)`: waits for the tool list, finds `self.show_dashboard` and calls it. If the board does not have it, or it fails, it logs and goes on: the spoken answer never depends on the screen.
- What each turn does:

| Question | View |
|---|---|
| Weather, local, data found | `meteo` with that city and day |
| Weather, local, no data | `none` |
| Time, local | `orologio` |
| Dashboard asked by name, local | weather: as the weather row, for the saved city today; clock: `orologio`; timer: `timer`, or no change if none is running |
| Close, local | `none`, and "Done!" / "Fatto!" |
| Face or sleep, local | `none` |
| Thanks or bye, local | no change |
| Anything for the model | `none` before the request, then what the tools open |
| Nothing understood | no change |

- Asking for a dashboard by name has its own intent, `dashboard`, checked before the time and the weather. It must be the whole sentence, with the optional "jarvis" or "tha" in front, and either a verb or the word "dashboard":
  - English: "show", "show me" or "open", then "the weather", "the clock" or "the timer", with or without "dashboard"; also "weather dashboard", "clock dashboard", "timer dashboard"
  - Italian: "mostra", "mostrami", "apri" or "fammi vedere", then "il meteo", "l'orologio" or "il timer"; or "la dashboard" with "meteo", "del meteo", "dell'orologio", "del timer"; also "meteo dashboard", "dashboard meteo", "dashboard orologio", "dashboard timer"
  - Tha also says the forecast or the time, as for the normal question. For the timer it says "Here you go!" / "Ecco!", or "No timer is running." / "Non c'è nessun timer attivo." (`no_timer` in `texts.py`)
- The close command has its own intent, `close`, with the reply `closed` in `texts.py`. It is checked before the weather one, which would match "chiudi il meteo". It must be the whole sentence, with the optional "jarvis" or "tha" in front:
  - English: "close" or "hide", then "the weather", "the clock", "the dashboard" or "the screen"
  - Italian: "chiudi" or "nascondi", then "il meteo", "l'orologio", "la dashboard" or "lo schermo"
  - "close the timer" and "chiudi il timer" are not in the list: they go to the model, which can cancel it
- Names: the model sees `self_show_dashboard`, because `McpClient` replaces the dots. `call_tool` recognizes it with `mcp.find("self.show_dashboard")`.
- The model's weather is always the saved city, today. `self.turn["forecast"]` holds one `asyncio.Task` with it: the two calls below can arrive together, and both wait for that task. If the turn is cancelled, the task is too.
  - `get_weather`: waits for the forecast, opens `meteo` and returns the forecast to the model.
  - `show_dashboard("meteo")`: waits for the forecast and calls the board with the data.
  - If the forecast fails, both return `Errore: meteo non disponibile`, the text used today, and the board is not called.
- `data` is removed from the description that the model receives, on a deep copy: `McpClient.tools` shares its content. If the model sends `data` anyway, it is dropped.
- The system prompts, in both languages: remove the two sentences about `show_dashboard`; the weather opens by itself; for a timer, convert the time to seconds and call the tool; if a tool answers with an error, say it.

### Timer

```mermaid
stateDiagram-v2
    [*] --> Off
    Off --> Running: set_timer
    Running --> Off: cancel_timer
    Running --> Due: time is over
    Due --> Ringing: board idle
    Due --> Off: cancel_timer
    Ringing --> Off: BOOT, touch or Jarvis
    Ringing --> Missed: 1 minute
    Missed --> Off: next conversation
```

- **Due** means that the time is over but the board cannot ring yet. The screen already shows `00:00` and the bell. A new `set_timer` is refused while Running or Due, and `cancel_timer` works in both.
- The rules are in `tha_timer.h`, a small class without LVGL or ESP-IDF. It receives the current time and whether the board is idle, so it is tested on a computer. Time comes from `esp_timer`, not from the clock, which can change.
- `ThaDisplay` owns the timer. Tools (main task), the face timer (LVGL task), BOOT and touch all use it, so every access holds `DisplayLockGuard`.
- The face timer (every 40 ms) moves it forward. It never plays a sound directly: it uses `Application::Schedule`, one sound at a time. When the scheduled call runs, it checks again that the timer is Ringing and the board is idle, otherwise the microphone would send the ring to the server.
- What happens while Due depends on the board:

| Board | Action |
|---|---|
| Idle | ring; the minute starts now |
| Listening, no answer on the way | `CloseConversation()`, once; idle follows |
| Speaking, or listening while Tha thinks | wait: the answer, for example the one that confirms a short timer, must be heard |
| Connecting | wait, it becomes listening or idle |
| Pairing, updating, Wi-Fi setup, any other | wait, and never call `CloseConversation()`: it would interrupt them |

- **"Jarvis"** needs no change to xiaozhi: Ringing and Missed end when the board leaves idle.
- **Sleep:** Tha is awake while Due, Ringing or Missed, also after "go to sleep". The sleep request itself is not cleared. If both sleep and the timer want to close the conversation, it is closed once.
- **BOOT and touch** ask the timer first. If it was ringing, they stop it, clear the queued sound with `ResetDecoder()`, and do nothing else. This includes a long touch.
- **Missed:** after a minute of ringing, `00:00` and the bell stay on the screen without sound, so the user can see that it ended.
- A timer lives in memory: a restart of the board loses it.

## Files

```text
docs/assets/dashboard-mockup.html   new: the views, for approval
server/app/weather.py               is_day, icon, data for the board
server/app/intents.py               "dashboard" and "close" commands
server/app/session.py               _show, one forecast for each turn, call_tool
server/app/texts.py                 prompts, "Today", "Tomorrow", closing phrase
server/client/test_client.py        same tool names and arguments as the board
server/tests/                       fake_llm.py and the tests below
firmware/boards/tha-freenove-2.8/
  tha_timer.h                       new: timer rules
  tha_dashboard.{h,cc}              new: LVGL objects of the three views
  tha_display.{h,cc}                small face, which view to show, ring
  tha_board.cc                      three tools, BOOT and touch stop the ring
  config.json                       the font for large numbers
firmware/tests/test_timer.cc        new: runs on a computer
.github/workflows/ci.yml            job that compiles and runs it
docs/                               firmware.md, voice-server.md, roadmap.md, README.md
```

No new dependency, no change to the database, to the web page or to `xiaozhi.patch`.

The test client calls its tools `show_face` and `show_dashboard`, while the board uses `self.` names, so today the server does not find them there. This step aligns them, and makes `data` optional there too: the helper `_tool` marks every argument as required. `fake_llm.py` calls `self_show_dashboard`.

## Errors

| Case | What the user notices |
|---|---|
| Open-Meteo does not answer | Tha says it cannot get the weather; no weather view |
| The board refuses the data or does not answer in 5 s | The spoken answer arrives anyway, without the view |
| Second timer | Tha says one is already running and how much is left |
| Cancel without a timer | Tha says there is none |
| More than 24 hours, or zero | Tha says it cannot |
| Server off while a timer runs | The disconnected face with the remaining time at the top; it still rings |
| Volume at zero | Only the screen shows that the timer ended |
| AI key missing or limit reached | Simple timer requests still work; the others do not |

## Tasks

Two pull requests after this one, each on top of the previous.

**Server** (`feat/step4-server`)

1. `weather.py`: icon, `is_day`, data for the board, with tests.
2. `intents.py` and `texts.py`: dashboard and close commands, phrases and prompts, with tests.
3. `session.py`: `_show`, the table of views, one forecast for each turn, `data` hidden from the model, with tests.
4. Test client and `fake_llm.py` with the `self.` names; check with the test client.

**Firmware** (`feat/step4-firmware`)

5. Mock-up of the views and of the small face. **Stop: the user approves it.**
6. `tha_timer.h` with its test and the CI job.
7. Small face: scale and origin, the movement, which problems use the full screen.
8. `tha_dashboard`: weather and clock, `self.show_dashboard`.
9. Timer view, `self.set_timer`, `self.cancel_timer`, ring, BOOT and touch.
10. Checks on the board with the user, then docs and status in the README and `docs/roadmap.md`.

## Tests

- pytest:
  - icon for every weather code, by day and by night; `rain` missing
  - every close phrase closes and does not open the weather; "che tempo fa" still opens it; "chiudi il timer" goes to the model
  - every phrase that asks for a dashboard by name opens it without the model; "show me the weather in Milan" still gives the weather of Milan; the timer one with no timer running
  - the view of every row in the table above, with a board that has the tool, does not have it, or does not answer
  - `get_weather` and `show_dashboard("meteo")` in the same turn make one request to Open-Meteo, and both report its failure
  - the model never sees `data`, and a value it sends is replaced
  - local weather for another city and for tomorrow sends that city and day
- `test_timer.cc`: set, second set refused, cancel, end while idle, Due while busy and then ringing, cancel and set while Due, stop, leaving idle, stop after a minute, missed, new timer after missed.
- `./install.sh --build-only` builds.
- On the board, with the user:
  1. weather for today, tomorrow and another city, in both languages; accented letters; voice and screen agree
  2. "meteo dashboard", "mostra l'orologio" and "mostra il timer", with and without a timer; weather stays open after the answer and after "thanks"; closes with another question and with "chiudi il meteo"
  3. clock, and midnight if possible
  4. timer of 10 seconds: ring, stopped by BOOT, by touch, by "Jarvis" and by itself after a minute
  5. timer that ends while listening, while thinking and while Tha speaks; a 3 second timer still gets its spoken confirmation
  6. second timer refused, cancel, cancel without a timer
  7. timer with the server off: the remaining time is visible and it rings
  8. weather opened while a timer runs, then closed: the countdown comes back
  9. weather and clock without an AI key
  10. every state of the small face, and smooth movement

## Risks

- **"Jarvis" may not be heard while the timer rings**: the board has no echo cancelling. The pauses in the ring help; BOOT and touch always work.
- **Smooth movement with more objects on the screen.** The dashboards change at most once a second. If the face slows down, remove the movement first.
- **Closing the conversation when a timer ends** can cut a question the user is asking at that moment.
- **The model converts "ten minutes" to seconds** and can be wrong. The countdown on the screen shows the value at once.

## Out of scope

More than one timer or names for timers, asking how much time is left (the screen shows it), alarms at a given time, a weather view that refreshes itself, forecasts beyond 14 days, "Ehi Tha" (step 5).
