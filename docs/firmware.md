# Tha on the board

Tha's board is a Freenove ESP32-S3 with a 2.8-inch screen, without touch. It listens, plays the answer and shows Tha's face. The server does the thinking: see [How the voice server works](voice-server.md). The firmware is [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) `v2.6.1`, with our patch and our board in `firmware/`.

## What you need

- The board: Freenove ESP32-S3 2.8" LCD and its USB cable.
- A Mac with Docker running (the first build downloads the ESP-IDF image and takes a while).
- [uv](https://docs.astral.sh/uv/) for `uvx` (`brew install uv`).
- The server running on this computer (see [Setup](../README.md#setup)), and your phone for Wi-Fi setup.

## Install and update

Connect the board by USB, then from the repository root:

```bash
cd firmware
./install.sh
```

The script puts this computer's address in the firmware, builds it in the official ESP-IDF Docker image, then flashes the board with `esptool`. Run it again for every update: Wi-Fi and pairing are kept.

| Command | Does |
|---|---|
| `./install.sh` | Builds and flashes |
| `./install.sh --build-only` | Builds, flashes nothing |
| `./install.sh http://<computer-address>:8001/xiaozhi/ota/` | Uses this address instead of the detected one |
| `./install.sh "http://$(scutil --get LocalHostName).local:8001/xiaozhi/ota/"` | On a Mac: uses its name, so the board still finds it when its IP address changes |
| `./install.sh https://<domain>/xiaozhi/ota/` | Encrypted connection, see [below](#encrypted-connection) |

Pass the address when the detected one is wrong (for example with a VPN on); it must start with `http://` or `https://` and contain no spaces or quotes. With no board connected, the script builds and stops. With several serial ports, run it in a terminal to choose one.

### Encrypted connection

By default the voice and the token of the board travel unencrypted on the home network. With [HTTPS](../README.md#open-the-page-from-other-devices) turned on, the board can use the same domain:

1. In `server/`, run `docker compose up -d --build`. Update the server first: the new firmware does not work with the old one.
2. Connect the board by USB and install the firmware with the domain. In `firmware/`, with `WEB_CERT=cloudflare`:

   ```bash
   ./install.sh https://tha.example.com/xiaozhi/ota/
   ```

   With `WEB_CERT=local`, add the `root.crt` you copied out of Caddy:

   ```bash
   ./install.sh --ca ../server/root.crt https://my-computer.local/xiaozhi/ota/
   ```

Wi-Fi and pairing are kept. From then on the board talks only to a server with a valid certificate for that name, and never goes back to plain HTTP: pass the same address at every update. To return to an unencrypted connection, install again with the `http://` address.

With `local`, the certificate is inside the firmware. If you delete the `caddy_data` volume, Caddy makes a new one: copy `root.crt` out and install again.

## First start

1. Plug in the board. With no Wi-Fi saved, it opens its own Wi-Fi network and shows the name on the screen.
2. Join that network from your phone and follow the setup page. Choose your home Wi-Fi and enter its password.
3. The board connects to the server and shows a **pairing code** of six digits.
4. On the server web page (`http://127.0.0.1:8000`), open **Settings** and then **Boards**. Enter the code and approve it. The board then saves its token and shows the normal face.

The code lasts 10 minutes. To pair again, see [Pairing a board](voice-server.md#pairing-a-board).

## Using it

| Action | Result |
|---|---|
| Press **BOOT** (the button on the board) | Starts listening; press again to stop. While a timer rings, only stops the ring |
| Say **"Thavis"**, like the English name "Davis" | Starts listening (wake word); also stops a ringing timer |

The **Board** page of the web app does the same without the voice: wake Tha, put it to sleep, stop a ringing timer, write a question, change volume and brightness. Volume and brightness are saved on the board, but a volume of 0 becomes 10 after a restart.

Tha understands English and Italian, and answers in the language set in the web page. It answers with voice and shows its state on the face.

### States of the face

| Face | When |
|---|---|
| Neutral, eyes open | Awake, waiting for "Thavis" |
| Listening / Thinking / Speaking | It hears you / prepares the answer / talks, from the first sound of the voice |
| Happy, sad, surprised, angry | Shown by `show_face` or by the answer |
| Error | No API key, a rejected key, the request limit reached, or the AI service not answering |
| Disconnected | The server does not answer |
| Sleeping | When asked to sleep, or after 2 minutes without an interaction: eyes closed, "z z z" |

Tha shows a face when you ask ("make a happy face") or when a reply calls for it (`show_face`: `neutral`, `happy`, `sad`, `surprised`, `angry`).

### Going to sleep

After an answer Tha keeps listening for 10 seconds, so you can ask again without the wake word. Then it stops listening and stays awake, waiting for "Thavis" or BOOT. After 2 minutes without an interaction it shows the sleeping face.

Say "go to sleep" or "goodnight" (English or Italian) to close the conversation and put Tha to sleep at once. BOOT or "Thavis" wakes it. Some simple commands are answered by the server without the AI, see [How the voice server works](voice-server.md#one-question-step-by-step).

### Dashboards and timer

Tha gets smaller and the rest of the screen shows one view: Tha is at the top left for the weather, in the center for the clock and the timer. A view that only goes with an answer ("what time is it") closes after 30 seconds; one asked for by name ("show me the clock"), or opened from the web page, stays open. What opens and closes each one: [Dashboards](voice-server.md#dashboards).

| View | Shows |
|---|---|
| Weather | City, day and date, a drawing, temperature, condition, high and low, and chance of rain. It does not refresh by itself |
| Clock | Time and date |
| Timer | Time left, with a bar that empties |

When the view changes, Tha plays one of three animations, picked at random: it hops to its new place, its halo becomes a hoop that sweeps the screen, or it hides behind the edge and peeks out. Reference: [transition-mockup.html](assets/transition-mockup.html), to open in a browser.

- **One timer at a time**, from 1 second to 24 hours. Simple requests ("set a timer for ten minutes", "stop the timer") work without an AI key. A running timer also rings with the server off.
- When another view is open, the time left is at the top.
- When the time is over, Tha rings until BOOT or "Thavis", for one minute at most. Then `00:00` stays on the screen until the next conversation. If Tha is speaking, it finishes first.
- A restart of the board loses the timer.

### Volume and brightness

When the volume or the brightness changes, by voice or from the web page, a slider comes in at the top, above everything, moves from the old value to the new one and leaves after 2 seconds. A speaker or a sun says which one it is. A command that asks for the value already set shows no slider.

The face shows neither the time nor the battery: ask "what time is it" or "show the board status". There is no warning when the battery is low.

## Taking it to another network

The computer's address is compiled into the firmware. With an IP address, which is the default, the board cannot find the server when the computer gets another one (another Wi-Fi, a VPN, a router change): run `./install.sh` again.

With the computer's `.local` name (command above) there is nothing to reinstall. Pass the name at every update, or the script goes back to the IP address. Some networks, such as guest ones, block these names: use the IP address there. If you rename the computer, install again.

The board asks for Wi-Fi again when it has no known network for about 60 seconds. It keeps up to 10 saved networks.

## Wake word

The board recognises "Thavis" by itself, with MultiNet, Espressif's engine for spoken commands, and sends no sound to the server until it hears it. The word is written `davis` in `firmware/boards/tha-freenove-2.8/config.json`, next to its threshold: a lower one hears the word more easily, but also wakes up by mistake more often. How the threshold was chosen: [first measurement](plans/step-5-wake-word.md#first-measurement).

## How it works

```mermaid
flowchart TB
    B[Board: microphone, speaker, screen]
    S[Server on this computer]
    L[LLM provider]
    B -- "audio and tools, WebSocket" --> S
    S -- "answer audio, face, tts" --> B
    S -- "questions" --> L
```

The board sends sound and shows what the server says; it reports its state to the server all the time, and gets back the commands of the web page: see [Board page](voice-server.md#board-page). `show_face`, `go_to_sleep`, `show_dashboard`, `set_timer` and `cancel_timer` are tools the board registers, and the server calls them through MCP.

## Troubleshooting

| Problem | Check |
|---|---|
| Disconnected face, "Can't reach the server" | The server runs (`http://127.0.0.1:8000/health` answers on the computer); the firmware has this computer's current address or its `.local` name; board and computer share the network |
| Error face, no voice | The server has no API key or the limit is reached. Check Settings on the web page. |
| Board cannot reach the server, computer is the same | Mac firewall: allow incoming connections for the server on port 8001 (System Settings, Network, Firewall). |
| Disconnected face only after installing with `https://` | `docker compose logs caddy`; the page opens at the same domain from another device; with `local`, the firmware has the current `root.crt`; no other server address is saved in the board's Wi-Fi setup page, because that one wins |
| Board does not answer over USB, `install.sh` cannot flash | Unplug and replug the cable. Use a cable that carries data, not only power. Then run again. |
| Want to see what the board does | Serial log at **115200** baud: `screen /dev/cu.usbmodem* 115200` (quit: Ctrl-A, K) |
| Pairing code not accepted | Expired (10 minutes) or mistyped: check the code on the board |

## Tested on the board

Tried on the real board: pairing, questions by wake word, interrupting Tha with BOOT, the server stopped and started again during an answer, the computer put to sleep during a conversation, updates with `./install.sh` that keep Wi-Fi and pairing, dashboards, timer and the Board page of the web app. The Board page was then rebuilt with React, and the new one was tried only with a fake board.

Not tried yet:

- "Thavis" from 2 metres, and how often it wakes up by mistake in a day. From close up it works.
- "Thavis" to stop a ringing timer or interrupt an answer.
- The key removed from the server and added again.
- The board removed from the page and paired again.
- The server stopped while the board starts, and Wi-Fi switched off.
- Wi-Fi setup after 60 seconds without a known network, and the list of 10 saved networks.
