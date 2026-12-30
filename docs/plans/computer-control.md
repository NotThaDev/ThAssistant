# Control the computer

Goal: say "open Spotify" or "shut down the Mac" and Tha does it, asking for a confirmation when the action is risky.

This plan covers the first pull request: voice commands on macOS. The dashboards and the other systems follow, see [Next pull requests](#next-pull-requests).

## Decisions

Chosen by the user:

- **macOS first**, then Windows and Linux with the same messages.
- **One default computer, the others by name.** The default is chosen in the web page. "Shut down the studio" picks another one.
- **Closing an app, suspending, restarting and shutting down need a confirmation by voice.** The other actions are immediate.
- **No admin rights.** Values that need them, such as some temperatures, are not shown.
- **Voice commands first**, the dashboards later.
- **The pairing code is on the board**, on a screen of its own with Tha above, and is typed on the computer. The web page is not needed to pair. This needs new firmware.
- **The connection is encrypted**, and the program recognizes the real server.
- **Media commands work for every app that plays**, also videos in the browser, such as YouTube, Netflix and Prime Video.

Proposed here:

- **The program connects to the server, never the other way round.** It opens a WebSocket to a new encrypted port, 8002, so the computer has no open port and the server can send a command at once.
- **Python with `uv`, in `computer/`.** One file with one dependency, `websockets`, the version the server already uses. The macOS functions are called with `osascript -l JavaScript`, which is part of the system. `uv` is already needed to run the server without Docker, and downloads Python by itself.
- **The server owns the list of actions**, and the program checks it again. The program does not describe its own tools to the language model, as the board does: a false computer could write instructions for the model there.
- **The model understands the sentence, the server decides.** There are too many ways to say "open an app" for fixed rules. The model gets one tool, `control_computer`. The confirmation is outside the model, which cannot skip it.
- **The server makes its own certificate, and the program accepts only that one.** Browsers refuse a certificate made at home, which is why the HTTPS of the web page needs Caddy and more setup. This program is ours: it saves the certificate at the pairing and refuses any other. No domain, no Caddy, nothing to set up. See [Security](#security).
- **A new table, `computers`**, not a new kind of board: a computer has a name and no screen, voice or saved state.

## Actions

| Action | Confirmation | How, on macOS |
|---|---|---|
| `open_app` (`app`) | no | `open -a <full path>` |
| `close_app` (`app`) | yes | `NSRunningApplication.terminate` from `osascript -l JavaScript`, never a forced close |
| `volume_set` (`level`, 0 to 100), `volume_up`, `volume_down`, `mute`, `unmute` | no | `osascript`, steps of 10 |
| `media_play`, `media_pause`, `media_next`, `media_previous` | no | the "Now Playing" function of macOS (`MediaRemote`), from `osascript -l JavaScript` |
| `lock` | no | `SACLockScreenImmediate` with `ctypes`; it is a private function, so an update of macOS can remove it |
| `suspend` | yes | `pmset sleepnow` |
| `restart`, `shut_down` | yes | AppleScript to System Events |

- **App names.** The program compares the name with the installed apps, by file name and by the name shown in the system language ("Calculator" and "Calcolatrice"). Only an app found this way is opened. The name never reaches a shell or the text of a script: programs run with a list of arguments, and scripts read the name from there. With no match, the answer has up to 5 similar names.
- **Media.** The command goes to what macOS shows as "Now Playing", as the keys of the keyboard do: Spotify, Music, or a browser tab with YouTube, Netflix or Prime Video. With more than one, macOS chooses. Next and previous depend on the site: on a film they may do nothing.
  - `MediaRemote` is a private function, so an update of macOS can change it. If the trial fails, the other way is to press the media keys from the program, which needs the Accessibility permission. That permission lets a program control everything, so the user decides then.
- **Suspend, restart and shut down** answer first and act one second later, or the answer would be lost. An app with unsaved work can stop a restart: Tha says "I asked the Mac to restart", not "done".

Checked on macOS 27.3 on 29 December 2026: Calculator opened and closed without any permission, the Italian names of the apps can be read, `SACLockScreenImmediate` exists. On 30 December: a script can read what macOS has as "Now Playing" without any permission; a `websockets` client that trusts only the saved certificate connects to `uvicorn`, and refuses the same server with another certificate. From a LaunchAgent, with no question from macOS: play and pause on Spotify and on a video in Firefox, locking the screen, reading "Now Playing" and the volume, reaching the server by its `.local` name. **Not tried yet:** next and previous, Netflix and Prime Video, suspending, restarting.

## Flow

```mermaid
sequenceDiagram
    participant U as User
    participant S as Server
    participant M as Language model
    participant C as Program on the computer
    U->>S: "Shut down the Mac"
    S->>M: sentence and tools
    M->>S: control_computer(shut_down)
    S->>U: "Shut down MacBook? Say yes or no."
    U->>S: "Yes"
    S->>C: command, encrypted
    C->>S: ok
    S->>U: "I asked MacBook to shut down."
```

### Confirmation

- The tool does not run a risky action. It adds it to the current turn and answers the model "waiting for confirmation". The server then replaces the model's sentence with its own question, also in the saved history.
- **The action becomes `Session.pending` only after the whole question was spoken without errors.** If the model fails, the voice fails or the user interrupts, there is nothing to confirm. `_speak` hides its errors today, so it must report them.
- The next sentence with words in it takes `pending` away, before anything else happens. A whole-sentence yes ("sì", "si", "conferma", "yes", "go ahead") runs the action without the model. A whole-sentence no cancels it and Tha says so. Anything else cancels it and is answered as usual. A noise with no words changes nothing.
- **Only the voice confirms.** A "yes" written in the web page cancels the action, as any other text. The first word is not removed as a misheard wake word, as `intents.match` does.
- Any `abort` message drops `pending`: the server cannot tell BOOT from the wake word. A `listen start` does not, because the board sends one right after the question.
- With no answer, the conversation closes after 10 seconds, as today, and `pending` goes with it. A "yes" in a new conversation does nothing. In manual mode the conversation stays open, so `pending` also ends after 20 seconds.
- Two risky actions in one sentence make one question that names both. Suspend, restart and shut down run last.
- `pending` keeps the id of the computer it was asked for, even if the default changes meanwhile. The question and the yes or no are saved in the history.

### Which computer

`computer` is optional in the tool. The tool description lists the names of the paired computers, so the model can use them. A missing name means the default, an unknown name is an error with the list of names. No tool is offered when no computer is paired.

When at least one computer is paired, a sentence that names one skips the fixed rules in `intents.py`: "computer", "pc", "mac", "macbook", "imac", "laptop", "portatile", or the name of a paired computer. Otherwise "good night, shut down the studio" would only put Tha to sleep. With no computer paired nothing changes.

The tool description says that volume and sleep without a computer in the sentence are about Tha.

## Pairing

The screen is in [pairing-mockup.html](../assets/pairing-mockup.html), to open in a browser: Tha above, the code in the middle, the time left below. With the right code Tha is happy and the screen shows the name of the computer for 3 seconds.

```mermaid
sequenceDiagram
    participant U as User
    participant C as Program on the computer
    participant S as Server
    participant B as Board
    U->>C: ./install.sh
    C->>S: start pairing, port 8002
    S->>B: code
    B->>U: 4821 7390
    U->>C: types the code
    C->>S: proof made from code and certificate
    S->>C: server's proof and token
    S->>B: "MacBook connected"
```

All values that are bytes travel in base64.

| Request on port 8002 | Sends | Receives |
|---|---|---|
| `POST /computer/pair` | `id`, `client_nonce` | `pairing`, `server_nonce` |
| `POST /computer/pair/confirm` | `pairing`, `name`, `proof` | `proof`, `token` |

- `./install.sh [server address]`: without an address it uses `localhost`, for the computer that runs the server. The program makes its `id`, a random UUID, and saves it before the first request, so a second try is the same computer.
- The nonces are 32 random bytes, new for each pairing. `pairing` is random too: only who started the pairing can use up its attempts.
- The server makes an 8-digit code and shows it on the connected boards. If there is none, the program says to turn one on.
- The key is `scrypt(code, salt = client_nonce + server_nonce, n = 2^15, r = 8, p = 1)`, 32 bytes. The proof is `HMAC-SHA256(key, side + client_nonce + server_nonce + certificate)`, where `side` is `client` or `server` and the certificate is in DER form. The program takes it from its own TLS connection, the server uses its own.
- The program waits 10 seconds for the answer to its proof, then gives up.
- The code lasts 2 minutes and ends after 5 wrong attempts, when the screen closes. One pairing at a time.
- Only when the server's proof is right does the program save address, certificate and token, next to the id, in `~/Library/Application Support/Tha/computer.json`, readable only by the user (mode 600). If the last answer is lost, the user starts again, and the computer keeps its name and stays the default.
- The first paired computer becomes the default. If the default is removed, the oldest one left takes its place.
- The name starts as the name of the computer, at most 32 letters, digits, spaces and `-_'.`. Two computers cannot have the same name, ignoring upper and lower case: the second one gets a number.
- The web page, under Settings, Computers, shows the list: rename, set as default, remove, connected or not.

### On the board

- The screen is a new view, `codice`, sent like the dashboards opened from the web page. Its `data` has the texts, the code and the seconds left, so the board closes it by itself. The server closes it before that when the attempts are finished.
- A question answered meanwhile does not replace it: the other views wait until it closes. Only a ringing timer covers it, and the code comes back after that.
- Tha is always awake there, even if it was sleeping, and happy with the right code.
- The board reports `"pairing": true` in its status when it knows this view. If the connected boards have an older firmware, the program says to update them, instead of asking for a code that nobody sees.
- The language model cannot open the view. The code is not logged and not saved in the history.

## Messages

WebSocket `/computer/v1/` on port 8002, JSON text messages, with `Device-Id` and `Authorization: Bearer <token>` in the headers. A wrong token is refused before the connection opens, as for the board.

| From | Message |
|---|---|
| server | `{"id": 1, "action": "open_app", "app": "Spotify"}` |
| program | `{"id": 1, "ok": true}`, or `{"id": 1, "ok": false, "error": "app_not_found", "similar": [...]}` |

Errors: `app_not_found`, `app_not_open`, `nothing_playing`, `no_permission`, `unknown_action`, `failed`.

A command has 5 seconds to answer. One connection for each computer: a new one replaces the old one. The token is checked again once the connection is registered, in case the computer was removed meanwhile. When a connection closes, its waiting commands fail at once. The program connects again by itself, waiting 1 to 30 seconds.

## Security

- **Encryption:** port 8002 answers only with TLS. At the first start the server makes a certificate and its private key with `cryptography`, already installed. They are in the table `settings`, the private key encrypted with `SECRET_KEY`, so Docker and the local run use the same ones. Without `SECRET_KEY` the port stays closed and the web page says why. If `SECRET_KEY` changes, the computers must be paired again.
- **The real server:** after the pairing the program accepts only the saved certificate, so another device cannot take the place of the server. The address in the certificate is not compared, because the saved certificate itself is the check, and the server's address can change.
- **The first contact** is the only moment when the program does not know the certificate yet. The code protects it:
  - the program does not send the code, but a proof made from the code and the certificate it sees;
  - a device in the middle shows another certificate, so its proof does not match and the server refuses;
  - the server answers with its own proof, which needs the code too. The side is part of the proof, so the program's own proof cannot be sent back to it;
  - both sides choose half of the salt, so nobody can prepare the keys of all the codes before. `scrypt` is slow on purpose: trying all the codes takes about 5 million seconds of one processor (0.05 seconds each, measured on this Mac), and the program waits 10.
- **Limit:** another device on the network can start pairings one after the other, and so show codes on the board and keep the user from pairing. It gets no control from that.
- **Limit:** the board still talks to the server without encryption, on port 8001. Who is already intercepting the board's traffic could read the code while it is on the screen, and use it if they also intercept the computer in those 2 minutes. The roadmap item "Encryption for the board", which [pull request 45](https://github.com/NotThaDev/ThAssistant/pull/45) adds, removes this limit. The certificate made here can be used there too.
- **Token:** as for the board, the database has only its hash.
- **What the language model provider sees:** the names of the paired computers, the apps the user names, and up to 5 similar names when one is not found. Never the full list of apps. Similar names are checked first: 64 characters each, no control characters.
- `DeviceGuard` applies as for the board: no browsers, small request bodies. The WebSocket refuses messages over 16 KB.
- Port 8002 has an app of its own, with only the routes of the computers. Today `serve.py` sends every port except 8001 to the web page, so this must be explicit, or the web page would be open on the network.
- **Two servers in one process.** `uvicorn` uses one TLS setting for all the ports of a server, so 8002 needs a second one. It starts after the first, which loads the database, and stops before it. One signal handler stops both, or a stop would hang until Docker kills the container.
- The program does not run as root and refuses any action outside its list.

## Errors

| Case | Tha says |
|---|---|
| The computer is off, not connected, or disconnects | "MacBook is not connected." |
| No answer in 5 seconds | "MacBook is not answering." |
| App not found | the model answers with the similar names |
| App to close is not open | "Spotify is not open." |
| Nothing is playing | "Nothing is playing on MacBook." |
| macOS denied the permission | "MacBook did not give me the permission. Check the privacy settings." |

After a "yes" the server says these sentences itself, in the language in use. Before that, the tool returns the error to the model, as the other tools do.

## Files

| File | Change |
|---|---|
| `computer/tha_computer.py` | new: pairing, connection, actions; one file |
| `computer/install.sh` | new: pairs, starts the program at login with a LaunchAgent, makes macOS ask for the permissions and checks them; `--uninstall` removes it |
| `computer/test_tha_computer.py` | new: action list, app names, certificate check, pairing proof; runs on Linux too |
| `server/app/computers.py` | new: pairing and WebSocket routes, connections, `run()`, tool definition, risky actions, in an app of its own |
| `server/app/serve.py` | the second server, on port 8002 with TLS, and the stop of both |
| `server/docker-compose.yml` | port 8002 |
| `server/app/boards.py` | `pairing` in the status report |
| `server/app/db.py` | table `computers` and its queries |
| `server/app/session.py` | the tool, `pending`, the yes or no |
| `server/app/intents.py` | `answer()` for yes and no; sentences that name a computer go to the model |
| `server/app/texts.py` | questions, results and errors in both languages; one line in the system prompt |
| `server/app/api.py` | `GET /api/computers`, `PATCH` and `DELETE /api/computers/{id}` |
| `server/web/src/pages/settings/computers.tsx`, `lib/computers.ts` | new section: rename, set as default, remove, online or not |
| `server/tests/` | `test_computers.py`, and cases in `test_session.py`, `test_intents.py`, `test_api.py` |
| `firmware/boards/tha-freenove-2.8/` | the pairing view in `tha_dashboard.*`, its place and Tha's in `tha_display.*`, `pairing` in the report of `tha_board.cc` |
| `docs/assets/pairing-mockup.html` | the mock-up of the pairing screen, in this pull request |
| `.github/workflows/ci.yml` | a job for the tests in `computer/`, and its path in both lists |
| `docs/computer.md`, `README.md`, `docs/roadmap.md`, `docs/voice-server.md`, guidelines skill | how to install it, permissions, limits, the new port 8002, the pairing screen |

[Pull request 45](https://github.com/NotThaDev/ThAssistant/pull/45) (HTTPS) also changes `api.py`, `docker-compose.yml`, `ci.yml`, the README, the roadmap, `voice-server.md` and the guidelines. [Pull request 49](https://github.com/NotThaDev/ThAssistant/pull/49) (start without `.env`) changes `db.py` and `api.py`, and makes `SECRET_KEY` at the first start: merged first, port 8002 works with nothing to set. The one merged last is rebased.

## Tasks

1. **Trial on the Mac, with the user present.** A throwaway script started by a LaunchAgent: lock, suspend, restart, and media commands with Spotify, YouTube, Netflix and Prime Video, in Safari and Chrome. Write here which permissions macOS asks for, to which program, and whether it also asks for Local Network: pairing from the Terminal can work while the LaunchAgent is blocked. The agent needs the full path of `uv`. If an action does not work without admin rights, stop and decide with the user.
2. Server: port 8002 with its certificate, table, pairing, WebSocket, `run()`. Tests with a fake computer and a fake board.
3. Server: tool, confirmation, intents, texts. Tests with the fake model.
4. Program: pairing, connection, actions, installer. Tests. The permissions are asked during the installation: a restart answers before it acts, so a refusal would be noticed too late.
5. Firmware: the pairing view, from the approved mock-up.
6. Web page: Computers section.
7. Docs and CI.
8. Checks below.

Tasks 2, 4 and 5 can go in parallel, because the messages are fixed above. Task 6 needs the API of task 2.

## Tests

Automatic:

- Pairing: right, wrong and expired code, 5 wrong attempts, attempts with another `pairing`, no board connected, a board with old firmware, two at the same time; removing a computer closes its connection.
- A device in the middle with another certificate: the server refuses its proof. A false server without the code, or one that sends the program's proof back: the program saves nothing.
- Port 8002 does not answer to `/api`, `/xiaozhi` or the web page. SIGTERM stops both servers in time.
- Connection: plain HTTP refused on 8002, another certificate refused by the program, wrong token. The same proof example is in both test suites, because the Docker tests cannot import `computer/`.
- The language model cannot open the pairing view.
- Confirmation: a risky action never reaches the computer before the yes; yes, no, another sentence, a noise, a written yes, after 20 seconds in manual mode, after BOOT, in a new conversation; the model or the voice fails, or the user interrupts, before the end of the question; two risky actions; the default changed between question and answer.
- An action outside the list is refused by the server and by the program.
- An app name with quotes, `;`, `$( )`, `../` or a leading `-` runs nothing.
- "Good night, turn off the computer" and "good night, shut down the studio" go to the model when that computer is paired; "good night" still puts Tha to sleep.

By hand:

- Server tests, Docker build, firmware build, tests of the program.
- On the board: the pairing screen in both languages, the time that runs out, the happy face, a question and a ringing timer meanwhile.
- Browser: rename, change the default, remove, at 375 px and desktop, light and dark.
- On the Mac with the board, in Italian and English: every action by voice. Restart and shutdown last, when the user says so.
- The Mac suspended and woken: the program connects again by itself.

## Next pull requests

1. The state of the computer on the board, with values that need no admin rights.
2. The apps and the media on the board, and the small media pill in the other views.
3. Windows.
4. Linux.

The roadmap item is done after the last one. Each system needs a real computer for the trial.

## Out of scope

Files, typing, mouse, screenshots, free commands, turning on a computer that is off, encrypting the connection of the board (separate roadmap item), choosing the apps from the web page (separate roadmap item).
