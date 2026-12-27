# Step 3: firmware

Goal: say "Jarvis" or press the button, ask, and hear the answer from the board, while Tha's face follows the conversation. Builds on steps 1 and 2.

## Decisions

Chosen by the user:

- **The firmware lives in this repository**, in `firmware/`. Only our files are here: a new board, the face and a small patch. The install script downloads xiaozhi-esp32 at a fixed version (`v2.6.1`). Reason: one repository and one pull request for each change. Cost: after an update of xiaozhi, the patch must be checked again.
- **Wake word until step 5: "Jarvis"** (`wn9_jarvis_tts`), included in Espressif's engine.
- **Pairing with a code.** The board shows a 6-digit code, the user types it in the web page, and the server gives the board its own token, which can be revoked.
- **A separate port for boards.** 8001 is open on the home network and answers only board requests. The web page stays on `127.0.0.1:8000`, because it has no HTTPS yet.

Proposed here:

- **Our own board type**, `tha-freenove-2.8`, copied from `freenove-esp32s3-display-2.8-lcd`. An update from xiaozhi cannot replace it, and our server never offers firmware updates.
- **One command installs the firmware**: `./install.sh`, for the first time and for every update. It builds in Docker and writes to the board from the computer. The official ESP-IDF image (`release-v6.1`, fixed by digest) builds the firmware, so ESP-IDF is not installed. Docker on a Mac cannot reach USB, so flashing uses `esptool` through `uvx`.
- **The face is drawn with LVGL shapes**, not with images: few objects, smooth movement, colors from one header.
- **A clock and the battery level** in the top corners. The face is drawn at 85% so that the halo and horns stay on the screen.
- **No subtitles.** Text appears under the face only for things the user must read: pairing code, Wi-Fi setup, errors.
- **The board checks the server every 30 seconds.** xiaozhi connects only when a conversation starts, so without this check a server that is off would be noticed only at the next question. The same check shows a missing key, and ends a conversation left open when the computer sleeps or loses the network without closing the connection.
- **The wake word audio is not sent** (`CONFIG_SEND_WAKE_WORD_DATA=n`): the server does not use it, and a short sound tells the user when to speak.
- **The board's own phrases are in English**, because xiaozhi fixes the language when it builds. Everything that comes from the server follows the language chosen in the web page.

## Flow

### Pairing

```mermaid
sequenceDiagram
    participant U as User
    participant B as Board
    participant S as Server
    B->>S: POST /xiaozhi/ota/ (device and client id)
    S-->>B: pairing code
    B->>U: shows and reads the code
    U->>S: types the code in the web page
    B->>S: POST /xiaozhi/ota/activate, every 3 s
    S-->>B: 200, approved
    B->>S: POST /xiaozhi/ota/
    S-->>B: WebSocket address and token, once
    B->>S: WebSocket with the token
```

- The `activation` answer needs three fields: `code`, which the board reads aloud, `message`, the only text it shows, so it must contain the code, and `challenge`, without which the board never asks for the approval.
- A code lasts 10 minutes and lives in memory. The same board gets the same code until it expires. At most 20 codes wait at once; when they are full, new requests get 503.
- The token is random (32 bytes). The database stores only its SHA-256, and the server sends it once. Later requests get the address without a token, and the board keeps the one it saved.
- A board is recognized by device id (MAC) and client id (random, stored on the board). If the client id changes, for example after erasing the flash, the board must pair again. The old pairing stays valid until the new code is approved.
- If the answer with the token is lost, or a board is removed from the page, its connections are refused. Remove it if it is still listed and restart the board to pair again.

### Port 8001

One process, two listening sockets passed to uvicorn. A dispatcher reads the local port of each request and sends port 8001 to a second FastAPI application that has only these routes. Everything else is 404 there. The start and stop events go to the main application, which loads the database and the speech models.

| Route | Access | Answer |
|---|---|---|
| `POST /xiaozhi/ota/` | open | `server_time`, `websocket.url`, and `activation` or, once, `websocket.token`. Never `mqtt` or `firmware` |
| `POST /xiaozhi/ota/activate` | open | 202 while waiting, 200 when approved |
| `GET /xiaozhi/status` | token | `{"llm": "ok"}` or `{"llm": "missing_key"}` |
| `WS /xiaozhi/v1/` | token | the protocol of step 1 |

- `websocket.url` is built from the `Host` header of the request, so the home address is not written in any file. A malformed `Host` gets 400.
- The board sends `Authorization: Bearer <token>`. The token must belong to the `Device-Id` of the request, and it is checked before the WebSocket is accepted. Every route on this port refuses requests with an `Origin` header, which come from browsers.
- For `/xiaozhi/status` the board uses the host of the saved WebSocket address, with the same token.
- On port 8000 the WebSocket stays without a token for the test client, reachable only from this computer.
- Request bodies are limited to 16 KB, also when sent in chunks, ids to 64 characters. Codes and tokens are never logged.

### Web page

In **Settings**, a "Boards" section: a field for the code with a "Pair" button, and the list of paired boards with the last connection and "Remove". Removing a board also closes its open connection. The routes `GET /api/boards`, `POST /api/boards` and `DELETE /api/boards/{id}` need sign-in, like the others.

| Case | Status, code | The page shows |
|---|---|---|
| Unknown or expired code | 404 `unknown_code` | "Code not found or expired. Check the code on the board." |
| Board already removed | 404 `not_found` | the updated list |

### Face

| State | Comes from | Look |
|---|---|---|
| Idle | device state | eyes open, slow blink, halo floats slowly |
| Sleeping | asked to sleep, or 2 minutes without an interaction (at first: a conversation ends, or idle for a minute) | eyes closed, "z z z", halo slips down and breathes |
| Listening | device state | eyes wider, halo sends out rings |
| Thinking | `thinking` from the server when the question ends | eyes look up and move from side to side, small flat mouth, a spark runs around the halo |
| Speaking | device state | mouth opens and closes; the halo flips like a coin when the answer starts |
| Error | `error` from the server or from the check | crossed eyes, wavy mouth, message |
| Disconnected | xiaozhi's `cancel` and `cloud_off`, or a failed check | eyes closed, halo gray and tilted, "Can't reach the server" |

- Disconnected wins over error, and error over the rest.
- `go_to_sleep`: asked to go to sleep, in any language, Tha answers, closes the conversation and shows the sleeping face until the next wake word or button press.
- xiaozhi resets the face to `neutral` every time it becomes idle. `ThaDisplay` therefore keeps "unreachable" and "missing key" apart from the emotion: only a check or an answer that works clears them, together with their message.
- xiaozhi's other icons, such as `link` during pairing and `gear` during Wi-Fi setup, show the idle face with the message below.
- The server sends `{"type": "llm", "emotion": "thinking"}` as soon as it detects the end of the question, and `neutral` if nothing was understood. Without it, the board would look as if it were still listening while the server works.
- `show_face(emotion)` accepts `neutral`, `happy`, `sad`, `surprised` and `angry`. The expression changes the eyes, mouth and halo while Tha speaks, and ends at the next question. When angry, two horns replace the halo. Any other value returns an error to the model.
- The user approved the look on an animated mock-up, [face-mockup.html](../assets/face-mockup.html): a rounded amethyst screen on `ink`, with the halo above it, like the logo. The firmware follows its sizes and movements.

## Changes to xiaozhi

`firmware/xiaozhi.patch` touches three files:

1. `main/Kconfig.projbuild`: the new board type.
2. `main/CMakeLists.txt`: its folder and fonts.
3. `main/application.cc`:
   - always use WebSocket, never MQTT, which we do not have
   - at startup, keep trying until the server answers, at most 30 seconds apart and with the alert sound only the first time. The original doubles the wait each time, so it could take up to 43 minutes to notice that the server is back, and it stops after 10 attempts
   - a way to close the conversation when the check fails

Everything else goes in the board folder. `ThaDisplay` extends `SpiLcdDisplay` and replaces `SetupUI`, `SetEmotion`, `SetChatMessage` and `SetTheme`. `SetTheme` is needed because xiaozhi calls it at startup and it would use labels that our screen does not create. A timer reads the device state for the other faces. xiaozhi also writes its version and hints as system text: these are hidden.

## Files

| File | Content |
|---|---|
| `firmware/install.sh` | does everything, see below |
| `firmware/xiaozhi.patch` | the three changes above |
| `firmware/boards/tha-freenove-2.8/` | `config.h`, `config.json`, board class |
| `firmware/boards/tha-freenove-2.8/tha_display.*`, `tha_colors.h` | the face and the palette |
| `server/app/serve.py` | the two sockets and the dispatcher |
| `server/app/boards.py` | port 8001 routes, codes, tokens |
| `server/app/db.py`, `api.py`, `session.py`, `texts.py` | `boards` table, routes, `thinking`, pairing text in both languages |
| `server/client/test_client.py` | accepts the `llm` message, optional pairing and token for port 8001 |
| `server/web/` | "Boards" section |
| `server/Dockerfile`, `docker-compose.yml` | start command, port 8001 |
| `server/tests/test_boards.py` | tests |
| `docs/firmware.md` | build, flash, Wi-Fi, pairing, how it works |

New table: `boards (device_id primary key, client_id, token_hash, created_at, last_seen)`.

### Install and update

With the board connected by USB, `./install.sh`:

1. downloads xiaozhi at the version written at the top of the script, only if it is not there yet
2. applies our patch and copies our board; if the patch no longer fits, it stops and says which file is the problem
3. builds in Docker
4. writes the firmware to the board with `esptool`, each part at its own address. The single merged file would probably erase Wi-Fi and pairing at every update

The script finds this computer's address on the home network, shows it and puts it in the firmware. If it is wrong, for example with a VPN, pass the right one: `./install.sh http://<computer-address>:8001/xiaozhi/ota/`. The address is never saved in the repository, and the download and build folders are in `.gitignore`.

Without a board connected, it stops after the build with a clear message. With more than one serial device, it asks which one to use.

| To change | Edit | Then |
|---|---|---|
| Face, colors, tools | `firmware/boards/tha-freenove-2.8/` | `./install.sh` |
| xiaozhi version | the version in `install.sh`, and the patch if it no longer fits | `./install.sh`, then test on the board again |

## Errors

| Problem | What the user notices |
|---|---|
| No Wi-Fi saved | the board opens its own network and shows its name |
| Server off, at startup or later | disconnected face within about 40 seconds, back to normal by itself within about 30 seconds of the server's return |
| Computer asleep during a conversation | the conversation ends, then the same face |
| Wi-Fi lost | disconnected face |
| Board removed from the page | disconnected face; after a restart, a new code |
| No key | error face, also while idle (within 30 seconds), and the spoken phrase |
| Key rejected, limit reached | error face and the spoken phrase, as in step 1 |

## Tasks

Two pull requests, in this order.

**Server** (`feat/step3-server`)

1. `boards` table, codes, tokens and port 8001, with tests.
2. `thinking` message and test client.
3. "Boards" section in the web page.
4. Verification with the test client on port 8001 and in the browser.

**Firmware** (`feat/step3-firmware`)

5. Animated mock-up of the face. The user approves it.
6. Build and flash the original board first, without changes, to know that the hardware works.
7. New board, patch and `install.sh`: pairing and a full conversation, still with the original face.
8. `ThaDisplay`, the check every 30 seconds and `show_face`.
9. Verification on the board, `docs/firmware.md`, status in the README and in `docs/roadmap.md`.

## Tests

- pytest:
  - pairing from the first request to the token; the token is sent only once
  - expired and unknown code; the limit of waiting codes; a different client id does not get the token and does not remove the old pairing
  - WebSocket refused without a token, with a wrong one, with the token of another board, and after removal; the open connection closes on removal
  - the activation answer has `code`, `challenge` and a `message` with the code, in both languages
  - both ports through the real dispatcher, HTTP and WebSocket; requests with `Origin`, a malformed `Host` or a body that is too large are refused
  - on port 8001, `/`, `/api/status` and `/health` answer 404; the board API needs sign-in
  - no token or code in the logs
  - `thinking` is sent at the end of the question, `neutral` when nothing was understood
- Browser: wrong code, right code, list, removal, at desktop and phone width.
- Install script: from a clean folder without a board, it builds and stops with the message; a patch that does not fit stops it before the build.
- On the board, with the user:
  1. Wi-Fi setup and pairing
  2. ten questions in English and Italian, by wake word and by button; note the time to the first word
  3. interrupt Tha while it speaks
  4. all states seen, sleeping included, and the colors checked on the real screen
  5. `show_face`: "make a happy face"
  6. server stopped while idle, during an answer and at startup; computer asleep during a conversation; Wi-Fi off; each time it recovers without a restart
  7. key removed and added again
  8. board removed from the page, then paired again
  9. `./install.sh` run again: Wi-Fi and pairing are still there

## Risks

- **Traffic on the home network is not encrypted**: the token and the voice can be read by someone already on the network. Accepted until HTTPS, which is planned after the steps.
- **Pairing trusts the home network.** Between the approval and the first request of the board, someone who copied both its ids could get the token, and the board would be refused. Someone on the network could also fill the 20 waiting codes, which blocks new pairings for up to 10 minutes. Boards already paired keep working.
- **Macs block incoming connections** when the firewall is on: port 8001 must be allowed for Docker.
- **If the computer's address changes**, the board loses the server. Reserve the address in the router, or run `./install.sh` again.
- **The board has one microphone and no echo cancelling**, so "Jarvis" may not be heard while Tha speaks. The button always works.

## Out of scope

Dashboards, timers and the small face (step 4), "Ehi Tha" (step 5), HTTPS, firmware updates over the network, running on battery, Italian for the board's own phrases.
