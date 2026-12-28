# Live board status in the Status page

Goal: open the Status page and see how the board is doing right now, without pressing Refresh. Today the page shows only the database, the API key and the latest answer.

## What the page shows

```
Status                                          (*) Live
+--------------+ +--------------+ +---------------------+
| Database     | | API key      | | Latest answer       |
+--------------+ +--------------+ +---------------------+

Board aa:bb:cc:dd:ee:ff   Online             Open Board >
+--------------+ +--------------+ +---------------------+
| Battery  76% | | Power ~0.7 W | | Memory   84 KB free |
| [#######---] | | [########--] | | [######----]        |
| Charging     | | Estimated    | | Lowest 61 KB        |
+--------------+ +--------------+ +---------------------+
+--------------+ +--------------+ +---------------------+
| Wi-Fi signal | | Chip temp.   | | Free memory         |
| -58 dBm      | | 47 °C        | | last 5 minutes      |
| ~~~/\~~~~~~  | | ~~~~~/~~~~~  | | ~~~~\~~~~~~         |
+--------------+ +--------------+ +---------------------+
Network, address, uptime, last restart, firmware, last connection
```

One section for each paired board, one column on a phone. Volume, brightness and the timer stay in the Board page.

## Decisions

Chosen by the user:

- **The data the server already has, plus new data from the board**: charging, uptime, reason of the last restart, free memory, network name and address, chip temperature.
- **The page is live, with a badge that says so**, and uses charts.
- **The last 5 minutes survive a restart, and a board that is off still shows its last data**, greyed out, with the time of the last value.
- **Colors follow the state**: green, orange or red for the value, the bar and the line. See [Levels](#levels).
- **The 24-hour history comes later**: it is in the [roadmap](../roadmap.md).

Proposed here:

- **From the board to the server: the board keeps pushing.** It already sends `POST /xiaozhi/status`, which the server holds for up to 8 seconds so that commands arrive at once. The server cannot call the board, which has no open port. The voice WebSocket is open only during a conversation, so it does not fit.
- **Faster only while someone looks.** With a Status page open, the server holds the request for 1.5 seconds instead of 8. The board sends the next one 0.5 seconds later, so a new value comes about every 2 seconds. With no page open nothing changes. This needs no new firmware.
- **From the server to the page: Server-Sent Events, not a WebSocket.** The data goes one way. SSE is plain HTTP: the session cookie, the host check and the security headers apply as they are, and the browser reconnects by itself. FastAPI has it built in (`fastapi.sse`), with a ping every 15 seconds. The page's policy allows it (`default-src 'self'`).
- **Everything on the page comes from the stream**, also the three tiles of today, or the badge would not be true. The Refresh button goes away.
- **The badge is about the page, not the board.** `Live` with a pulsing dot, `Connecting`, or `Reconnecting` with the last values greyed out. A board that is off has its own `Offline`. Text and icon, never color alone; no pulse with `prefers-reduced-motion`.
- **One saved state for each board, overwritten.** The server works in memory and copies the last report and the last 5 minutes to the column `boards.last_state` at most every 30 seconds, so the table does not grow. It reads the column once for each board after a start. A restart can lose the last 30 seconds.
- **The small lines do not use `recharts`**, which draws the Usage charts. Each one is one SVG `polyline` with no axes, redrawn every second. The line always fills the width, and the text under it says how many minutes it covers: with a fixed width of 5 minutes, a pause of the board left an empty space. The scale is at least 20 dB, 10 °C or 20 KB high, or a change of 1 °C would look like a jump.
- **"Connected to a computer by USB" is certain, "Charging" is a guess** and is labelled "estimated". The board has no charging pin, so the library compares the latest battery readings: on the real board it said "not charging" with the cable connected and the battery at 93%. The chip sees the USB signal of a computer, but not a wall charger or a power bank.
- **Memory is the internal RAM**, not the total with the 8 MB of PSRAM: the internal one is small, and running out of it is what crashes the board.
- **Network name and address are shown only to who is signed in, and only while the board is connected.** They are not stored, not logged and not sent to the language model.

## Levels

| Value | Green | Orange | Red |
|---|---|---|---|
| Battery | above 35% | 16 to 35% | 15% or less |
| Wi-Fi | -60 dBm or more, "Strong" | -61 to -75 dBm, "Fair" | below -75 dBm, "Weak" |
| Chip temperature | below 70 °C | 70 to 84 °C | 85 °C or more |
| Free memory | 40 KB or more | 20 to 39 KB | below 20 KB |

Orange and red also have a warning icon. The power has no level: it only follows the brightness.

The limits of temperature and memory are our choice. Espressif gives 65 °C as the highest temperature **of the air around** a chip with this kind of PSRAM ([datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)), and the chip is always warmer than the air. For the memory it gives no number, only the advice to keep a margin ([Wi-Fi guide](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/wifi-driver/wifi-performance-and-power-save.html)).

## Flow

```mermaid
sequenceDiagram
    participant B as Board
    participant S as Server
    participant P as Status page
    P->>S: GET /api/status/stream
    S-->>P: status, boards, last 5 minutes
    Note over S: frees the held request, hold is now 1.5 s
    loop about every 2 seconds
        B->>S: POST /xiaozhi/status
        S-->>P: new values
        S-->>B: commands, if any
    end
    P--xS: tab closed or hidden
    Note over S: hold back to 8 s
```

## Data

New fields of the board's report. All are optional, so the current firmware keeps working and the page shows `—`.

| Field | Value |
|---|---|
| `charging` | true or false |
| `usb` | true when a computer is connected |
| `uptime` | seconds since the start |
| `reset_reason` | text from `Board::ResetReasonName` |
| `heap_free`, `heap_min`, `heap_total` | bytes of internal RAM: free, lowest since the start, total |
| `temperature` | chip, whole °C |
| `ssid`, `ip` | network name, address |

A report refused by the server makes the board show the disconnected face, so a new field must never cause that: a value that is not valid becomes `null`, instead of refusing the whole report. The firmware replaces every byte of the network name outside printable ASCII with `?`, because a name can hold bytes that are not valid text and would break the JSON.

Each event of the stream is the whole state, so a lost one does no harm:

```json
{"status": {"db": "ok", "key_source": "db", "last_answer_at": "..."},
 "boards": [{"id": "...", "created_at": "...", "last_seen": "...",
   "live": {"battery": 76, "rssi": -58, "charging": true, "power": 0.7, "power_max": 0.7},
   "samples": [[1766930000, -58, 47, 86016]]}]}
```

`live` also has the other fields of the report, and is `null` when the board is not connected. Then `last` has the last known report, without `awake`, `ssid` and `ip`; it is `null` when the board is connected or never sent one. A sample is time, Wi-Fi, temperature, free memory. `boards` is `null` when the database does not answer.

## Changes

| File | Change |
|---|---|
| `server/app/live.py` | `WATCHED_SECONDS = 1.5`; `watch()`, a context manager that counts the open pages and frees the held requests; `wait()` picks the hold time and adds a sample, reading the new fields with `.get()`; `samples(device_id)` returns the last 5 minutes from a `deque(maxlen=300)`, cleared by `drop` |
| `server/app/boards.py` | new optional fields in `StatusIn`, with a `field_validator(mode="wrap")` that returns `None` when the value is not valid; at most 32 characters for `ssid` and `reset_reason`, 45 for `ip` |
| `server/app/db.py` | column `boards.last_state jsonb`, `get_state`, `save_state`; a new pairing clears it |
| `server/app/api.py` | `GET /api/status/stream` with `EventSourceResponse`: sends the state at once, then every second. Before each event it checks the session again and ends if it expired. Uses the code of `/status` and `board_status.power` |
| `server/app/serve.py` | A subclass of `uvicorn.Server` whose `handle_exit` tells the streams to end, or a page left open would delay every stop. `timeout_graceful_shutdown=8` is the safety net, long enough for the request held for a board |
| `server/web/src/lib/live-status.ts` | `useLiveStatus()`: opens the `EventSource` only while the tab is visible, returns data and connection state. The cleanup closes it, cancels the retry and ignores late answers, because StrictMode mounts twice |
| `server/web/src/lib/format.ts` | `uptimeText`, `kbText`, `resetText` (a crash, a watchdog and a brownout are warnings) |
| `server/web/src/components/live-badge.tsx`, `meter.tsx`, `sparkline.tsx` | New: badge, bar with `role="meter"`, line chart with a text summary (now, lowest, highest) |
| `server/web/src/pages/status.tsx` | The new page |
| `server/web/src/App.tsx`, `pages/settings/index.tsx` | `status`, `refreshStatus` and `statusIsFresh` go away: only the Status page used them. `getStatus` stays for the sign-in check |
| `firmware/boards/tha-freenove-2.8/tha_board.cc` | `BuildReport` sends the new fields: `heap_caps_get_free_size`, `heap_caps_get_minimum_free_size` and `heap_caps_get_total_size` with `MALLOC_CAP_INTERNAL` (`SystemInfo::GetFreeHeapSize` includes PSRAM), `ResetReasonName(esp_reset_reason())`, `WifiManager` for name and address. The temperature sensor starts once, without `ESP_ERROR_CHECK`: a failure must not restart the board |
| `docs/roadmap.md`, `docs/voice-server.md`, `docs/firmware.md`, `README.md` | The new page, stream and fields |

## Errors

- **The server stops or the network drops:** the browser reconnects by itself; the badge says `Reconnecting` and the values are greyed out.
- **The connection dies without an error**, for example when the computer sleeps: after 15 seconds without an event the page connects again.
- **The stream is refused** (session expired, server behind a proxy that is starting): `EventSource` gives no status code and does not retry. The page calls `getStatus()`, which leads to the sign-in page on 401, and otherwise tries again after 5 seconds.
- **The database is down**, also halfway through a read: the stream catches `psycopg.Error` around the whole state, because the error handlers cannot act once the answer has started. It sends `db: error` and `boards: null`, and stays open. The Database tile says so, and a message replaces the board sections.
- **The board loses power:** it shows `Online` for up to 25 seconds, as in the Board page: `ONLINE_SECONDS` does not change.
- **No board paired:** a short text with a link to Settings.
- **A sensor cannot be read:** the firmware sends `null`, the page shows `—`.

## Tasks

1. **Server: `live.py` and `boards.py`.** Done when tests cover: hold of 1.5 s with a page and 8 s without; opening a page frees a held request and keeps its commands; samples older than 5 minutes are left out; `drop` clears them; an old report and one with bad new fields both get 200. In `test_live.py`, the check of the whole report includes the new fields, and the `short_times` fixture resets the page count.
2. **Server: stream and stop.** Done when tests cover: 401 without a session, first event at once, new values after a report, a board going offline, the session expiring, and the database failing before and during the read. `httpx.ASGITransport` waits for the end of the response, so these read the generator directly. One test uses a real uvicorn: the page count goes back to 0 when the page leaves, and the server stops in less than 3 seconds with a stream open.
3. **Web.** Done when `npm test` covers the new functions of `format.ts` and `npm run build` passes.
4. **Firmware.** Done when `idf.py build` passes and the firmware tests still pass.
5. **Docs.** Done when they match the code.
6. **Check.** Server tests, Docker build, then the page from the Docker image, which sends the security policy: light and dark, 375 px and desktop, server stopped and started again, tab hidden and shown, the container stops in a few seconds with the page open, and the page also works through the Vite dev server.
7. **On the real board, with the user.** Flash, then: values change about every 2 seconds; a conversation with the page open has no gaps in the audio; the cable plugged and unplugged shows how late "charging" is; free memory does not go down during 10 minutes with the page open; the `server_check stack free` line in the log still shows a safe margin.

## Out of scope

- The 24-hour history: in the roadmap.
- The Board page keeps asking every 2 seconds. It can move to the same stream later.
- Alerts, for example for a low battery.
