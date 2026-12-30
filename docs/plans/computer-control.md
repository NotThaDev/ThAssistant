# Control the computer

Goal: say "open Spotify" or "shut down the Mac" and Tha does it, asking for a confirmation when the action is risky.

This plan covers the first pull request: voice commands on macOS. The dashboards and the other systems follow, see [Next pull requests](#next-pull-requests).

## Decisions

Chosen by the user:

- **macOS first**, then Windows and Linux with the same messages.
- **One default computer, the others by name.** The default is chosen in the web page. "Shut down the studio" picks another one.
- **Closing an app, suspending, restarting and shutting down need a confirmation by voice.** The other actions are immediate.
- **No admin rights.** Values that need them, such as some temperatures, are not shown.
- **Voice commands first.** No new firmware in this pull request.

Proposed here:

- **The program connects to the server, never the other way round.** It opens a WebSocket to port 8001, so the computer has no open port and the server can send a command at once.
- **Python with `uv`, in `computer/`.** One file with one dependency, `websockets`, the version the server already uses. The macOS functions are called with `osascript -l JavaScript`, which is part of the system. `uv` is already needed to run the server without Docker, and downloads Python by itself.
- **The server owns the list of actions**, and the program checks it again. The program does not describe its own tools to the language model, as the board does: a false computer could write instructions for the model there.
- **The model understands the sentence, the server decides.** There are too many ways to say "open an app" for fixed rules. The model gets one tool, `control_computer`. The confirmation is outside the model, which cannot skip it.
- **Both sides prove who they are, and commands are signed.** The connection is not encrypted, and on the home network another device could pretend to be the server. See [Security](#security).
- **A new table, `computers`**, not a new kind of board: a computer has a name and no screen, voice or saved state.

## Actions

| Action | Confirmation | How, on macOS |
|---|---|---|
| `open_app` | no | `open -a <full path>` |
| `close_app` | yes | `NSRunningApplication.terminate` from `osascript -l JavaScript`, never a forced close |
| `volume_set`, `volume_up`, `volume_down`, `mute`, `unmute` | no | `osascript`, steps of 10 |
| `music_play`, `music_pause`, `music_next`, `music_previous` | no | AppleScript to Spotify or Music |
| `lock` | no | `SACLockScreenImmediate` with `ctypes`; it is a private function, so an update of macOS can remove it |
| `suspend` | yes | `pmset sleepnow` |
| `restart`, `shut_down` | yes | AppleScript to System Events |

- **App names.** The program compares the name with the installed apps, by file name and by the name shown in the system language ("Calculator" and "Calcolatrice"). Only an app found this way is opened. The name never reaches a shell or the text of a script: programs run with a list of arguments, and scripts read the name from there. With no match, the answer has up to 5 similar names.
- **Music.** The player that is playing, else the one that is open, else an error. A video in the browser is not controlled: that needs the Accessibility permission, which lets a program control everything.
- **Suspend, restart and shut down** answer first and act one second later, or the answer would be lost. An app with unsaved work can stop a restart: Tha says "I asked the Mac to restart", not "done".

Checked on macOS 27.3 on 29 December 2026: Calculator opened and closed without any permission, the Italian names of the apps can be read, `SACLockScreenImmediate` exists. **Not tried yet:** locking, suspending, restarting, the music, and which permissions macOS asks for when the program starts at login.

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
    S->>C: signed command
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

As for the board: the program shows a 6-digit code in the terminal, the user writes it in the web page, under Settings, Computers.

- The codes are kept apart from those of the boards, or a computer could be saved as a board.
- `POST /computer/pair` on port 8001, with `Device-Id` and `Client-Id` headers and the name of the computer. It answers with a code while it waits and with the key, once, after the approval. The program asks again every 3 seconds.
- The program saves address, ids and key in `~/Library/Application Support/Tha/computer.json`, readable only by the user (mode 600).
- Each pairing uses a new `Client-Id`. If the answer with the key is lost, the program pairs again, and the computer keeps its name and stays the default.
- The first paired computer becomes the default. If the default is removed, the oldest one left takes its place.
- The name starts as the name of the computer, at most 32 letters, digits, spaces and `-_'.`. It can be changed in the web page. Two computers cannot have the same name, ignoring upper and lower case: the second one gets a number.

## Messages

WebSocket `/computer/v1/` on port 8001, JSON text messages.

| Step | From | Message |
|---|---|---|
| 1 | program | headers `Device-Id` and `X-Nonce`; an unknown computer is refused here |
| 2 | server | `{"nonce", "proof"}` |
| 3 | program | checks the proof, then `{"proof"}`; 10 seconds at most |
| 4 | server | `{"body": "{\"id\": 1, \"action\": \"open_app\", \"app\": \"Spotify\"}", "mac"}` |
| 5 | program | same form as step 4, with `{"id": 1, "ok": true}` or `{"id": 1, "ok": false, "error": "app_not_found", "similar": [...]}` |

A command has 5 seconds to answer. One connection for each computer: a new one replaces the old one, **only after its proof is right**. The computer is read again from the database after that, in case it was removed meanwhile. When a connection closes, its waiting commands fail at once. The id is given and the command is sent under one lock. The program connects again by itself, waiting 1 to 30 seconds.

## Security

- **Proof:** HMAC-SHA256 with the shared key over both nonces and the side ("server" or "client"). The key is never sent after the pairing.
- **Commands and answers:** signed with keys made from the shared key and both nonces, a different one for each direction and for the proof. The `id` must grow, so an old command cannot be sent again. Nonces are 32 bytes.
- **Before the proof:** at most 10 connections open, 10 seconds each. `DeviceGuard` does not look at WebSocket messages, so this route refuses any over 16 KB itself.
- **Similar names** are checked before the model sees them: at most 5, 64 characters each, no control characters.
- **Limits, written in the docs:** the key travels unencrypted once, during the pairing, and the program cannot check then that the server is the real one. An impostor on the network at that moment could get the actions of the list on this computer. Pair on a network you trust. Who listens on the home network can read the commands, but not change them or the answers. The key is stored in the database as it is, because the server needs it to sign.
- **What the language model provider sees:** the names of the paired computers, the apps the user names, and up to 5 similar names when one is not found. Never the full list of apps.
- `DeviceGuard` applies as for the board: no browsers, small request bodies.
- The program does not run as root and refuses any action outside its list.

## Errors

| Case | Tha says |
|---|---|
| The computer is off, not connected, or disconnects | "MacBook is not connected." |
| No answer in 5 seconds | "MacBook is not answering." |
| App not found | the model answers with the similar names |
| App to close is not open | "Spotify is not open." |
| No music player open | "No music app is open." |
| macOS denied the permission | "MacBook did not give me the permission. Check the privacy settings." |

After a "yes" the server says these sentences itself, in the language in use. Before that, the tool returns the error to the model, as the other tools do.

## Files

| File | Change |
|---|---|
| `computer/tha_computer.py` | new: pairing, connection, actions |
| `computer/install.sh` | new: pairs, starts the program at login with a LaunchAgent, makes macOS ask for the permissions and checks them; `--uninstall` removes it |
| `computer/test_tha_computer.py` | new: action list, app names, signatures; runs on Linux too |
| `server/app/computers.py` | new: pairing and WebSocket routes, connections, `run()`, tool definition, risky actions; does not import `boards.py`, which includes it |
| `server/app/boards.py` | includes the new routes in `device_app` |
| `server/app/db.py` | table `computers` and its queries |
| `server/app/session.py` | the tool, `pending`, the yes or no |
| `server/app/intents.py` | `answer()` for yes and no; sentences that name a computer go to the model |
| `server/app/texts.py` | questions, results and errors in both languages; one line in the system prompt |
| `server/app/api.py` | `GET` and `POST /api/computers`, `PATCH` and `DELETE /api/computers/{id}` |
| `server/web/src/pages/settings/computers.tsx`, `lib/computers.ts` | new section: pair, rename, set as default, remove, online or not |
| `server/tests/` | `test_computers.py`, and cases in `test_session.py`, `test_intents.py`, `test_api.py` |
| `.github/workflows/ci.yml` | a job for the tests in `computer/`, and its path in both lists |
| `docs/computer.md`, `README.md`, `docs/roadmap.md`, `docs/voice-server.md`, guidelines skill | how to install it, permissions, limits, the new routes on port 8001 |

[Pull request 45](https://github.com/NotThaDev/ThAssistant/pull/45) (HTTPS) also changes `api.py`, `ci.yml`, the README, the roadmap, `voice-server.md` and the guidelines. The one merged second is rebased.

## Tasks

1. **Trial on the Mac, with the user present.** A throwaway script started by a LaunchAgent: lock, suspend, music, restart. Write here which permissions macOS asks for, to which program, and whether it also asks for Local Network: pairing from the Terminal can work while the LaunchAgent is blocked. The agent needs the full path of `uv`. If an action does not work without admin rights, stop and decide with the user.
2. Server: table, pairing, WebSocket with the proofs, `run()`. Tests with a fake computer.
3. Server: tool, confirmation, intents, texts. Tests with the fake model.
4. Program: pairing, connection, actions, installer. Tests. The permissions are asked during the installation: a restart answers before it acts, so a refusal would be noticed too late.
5. Web page: Computers section.
6. Docs and CI.
7. Checks below.

Tasks 2 and 4 can go in parallel, because the messages are fixed above. Task 5 needs the API of task 2.

## Tests

Automatic:

- Pairing: right, wrong and expired code; the key goes out only once; removing a computer closes its connection.
- Connection: wrong proof on each side, no proof in 10 seconds, changed command or answer, repeated `id`, a wrong proof that does not disconnect the real program. The same signature examples are in both test suites, because the Docker tests cannot import `computer/`.
- Confirmation: a risky action never reaches the computer before the yes; yes, no, another sentence, a noise, a written yes, after 20 seconds in manual mode, after BOOT, in a new conversation; the model or the voice fails, or the user interrupts, before the end of the question; two risky actions; the default changed between question and answer.
- An action outside the list is refused by the server and by the program.
- An app name with quotes, `;`, `$( )`, `../` or a leading `-` runs nothing.
- "Good night, turn off the computer" and "good night, shut down the studio" go to the model when that computer is paired; "good night" still puts Tha to sleep.

By hand:

- Server tests, Docker build, tests of the program.
- Browser: pair, rename, change the default, remove, at 375 px and desktop, light and dark.
- On the Mac with the board, in Italian and English: every action by voice. Restart and shutdown last, when the user says so.
- The Mac suspended and woken: the program connects again by itself.

## Next pull requests

1. The state of the computer on the board, with values that need no admin rights.
2. The apps and the music on the board, and the small music pill in the other views.
3. Windows.
4. Linux.

The roadmap item is done after the last one. Each system needs a real computer for the trial.

## Out of scope

Files, typing, mouse, screenshots, free commands, turning on a computer that is off, music in the browser, choosing the apps from the web page (separate roadmap item).
