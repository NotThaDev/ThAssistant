# Step 5: wake word

Goal: "Ehi Tha Bot" and "Ehi NotTha" wake the board instead of "Jarvis", reliably and without waking up by itself. Builds on step 3.

## Decisions

Chosen by the user:

- **Two phrases wake Tha: "Ehi Tha Bot" and "Ehi NotTha"**, both always on. They are fixed, not configurable. They play on the user's nickname, Tha: "tha" is slang for "the", and the assistant is not the real Tha. "Ehi Tha" alone was dropped because it is probably too short.
- **The assistant is still called Tha.** Only the phrases that wake it change.
- **Done means:** for each phrase, at least 18 wake-ups out of 20 at 2 metres in a quiet room; for the two together, at most 1 false wake-up in a day of normal use.
- **If the trial fails, stop and decide with the numbers.** No second way is chosen in advance.

Proposed here:

- **MultiNet first**, with the English model `mn7_en`. MultiNet is Espressif's engine for spoken commands: it takes the phrases as text, so nothing has to be trained. The model is already in the sources we build (ESP-SR 2.4.7), xiaozhi can use it as a wake word, and its sound goes through the same cleaning as today's.
- **Several spellings in the trial.** The English model expects "hey" with an H, which Italians do not say, and "Tha" is said "Ta", so it is written `tah`. The trial listens for all the spellings at once and shows which ones are recognised.

### Ways compared

| Way | For | Against |
|---|---|---|
| **MultiNet, `mn7_en`** | No training, only settings and a small patch | Made for commands, not for listening all day: false wake-ups are the main doubt |
| WakeNet model made by Espressif | Same engine as "Jarvis", [free on request](https://github.com/espressif/esp-sr/issues/88) | A public request and an agreement to accept, no promised date, Italian not in the list of languages |
| microWakeWord, trained by us | Full control | Only three Italian Piper voices to train on; a new engine to add; the ESP-IDF component found is GPL-3.0 and not updated since January 2025 |

## What changes

| File | Change |
|---|---|
| `firmware/xiaozhi.patch` | `scripts/build.py` accepts `--wake-word custom`: today it always turns the custom wake word off, whatever the board asks for. `scripts/build_default_assets.py` accepts more spellings separated by `;`. `application.cc` tells the server when the wake word was heard; today that message is compiled out, because it goes with the wake word audio, which we do not send. Only for the trial: `custom_wake_word.cc` logs the matches and does nothing else |
| `firmware/boards/tha-freenove-2.8/config.json` | `CONFIG_SR_MN_EN_MULTINET7_QUANT`, `CONFIG_CUSTOM_WAKE_WORD`, `CONFIG_CUSTOM_WAKE_WORD_DISPLAY`, `CONFIG_CUSTOM_WAKE_WORD_THRESHOLD` |
| `firmware/install.sh` | `WAKE_WORD=custom` |
| `server/app/intents.py` and its tests | "Tha Bot" and "NotTha", also in the ways Whisper may write them, are accepted before and after a command, like "Jarvis" today |
| `docs/firmware.md`, `docs/voice-server.md`, `README.md`, `docs/roadmap.md` | New wake words, results of the trial, status |

`tha_board.cc` and `tha_display.cc` do not change: button, web page and timer do not depend on the engine. As today, the wake word is off while Tha listens and on while it speaks, so it can interrupt an answer.

## Flow

```mermaid
flowchart TB
    M["Microphone"] --> A["Audio cleaning"]
    A --> N["MultiNet: is it one of the spellings?"]
    N -->|"below the threshold"| A
    N -->|"above the threshold"| R{"Timer ringing?"}
    R -->|yes| S["Stop the ring"]
    S --> L["Start listening"]
    R -->|no| L
```

## Trial

One build, installed on the board, that **only writes the matches in the serial log and never starts a conversation**. Otherwise each match would open one: the wake word is off while Tha listens, so attempts would be lost, and the sound of the test would reach the server and the model. BOOT and the web page keep working.

It listens for these spellings with a low threshold, so the log shows also the weak matches:

- "Ehi Tha Bot": `hey tah bot`, `ay tah bot`
- "Ehi NotTha": `hey not tah`, `ay not tah`

1. The user says each phrase 20 times at 2 metres in a quiet room. The serial log gives spelling and score of each match.
2. The user talks normally, or plays a video in Italian, for 30 minutes near the board. The log gives the scores of the false matches.
3. Pick the threshold between the two groups, and keep only the spellings that help. The threshold is one for all of them.
4. Install the normal build, where a match starts a conversation, with the chosen threshold. Repeat point 1: 18 out of 20 are needed for each phrase to go on.

**Stop: show the numbers to the user.** If only one phrase passes, the user decides whether to keep that one alone. If the two groups overlap for both, or neither passes, the step does not go on without a decision: another phrase, a request to Espressif, or training a model.

## Errors

| Problem | What happens |
|---|---|
| A spelling is refused by the model | The board logs `invalid command` and never wakes by voice. Check the log at the first start; BOOT and the web page still work |
| Model missing from the build | The build stops with an error |
| The new firmware is worse than "Jarvis" | Install the previous version again with `./install.sh` from `main`: Wi-Fi and pairing are kept |

## Tasks

1. Patch, `config.json` and `install.sh` for the trial, with the log-only change. `./install.sh --build-only` passes, and the assets contain `mn7_en` and the four spellings.
2. Install on the board, after telling the user. Check the log: spellings accepted, free memory, no restarts.
3. Trial. **Stop: the user sees the numbers.**
4. Final spelling and threshold; remove the log-only change and what the trial does not need; send the message to the server.
5. `intents.py` with its tests.
6. A day of normal use. The server logs `wake word detected` with the time once the board sends the message: compare it with the real uses. No USB cable is needed.
7. Docs, status in the README and the roadmap.

## Tests

- pytest: both phrases and the ways Whisper writes them, before and after a command, in both languages; "Jarvis" is no longer needed but still accepted.
- `./install.sh --build-only` builds, also from a clean folder.
- On the board, with the user:
  1. 20 wake-ups at 2 metres for each phrase, and the day of normal use
  2. a ringing timer stopped by voice; an answer interrupted by voice; no wake-up by itself during a long answer
  3. face and dashboards still smooth, answers not slower to start
  4. memory: free internal RAM and PSRAM compared with the "Jarvis" version
  5. BOOT and the web page still wake Tha

## Risks

- **False wake-ups**, because MultiNet is made to listen for a few seconds after a wake word, not all day. Two phrases give more chances than one, and both are short: "Ehi NotTha" is close to the Italian "è notte". The trial measures them before anything else is built.
- **More memory and processor time** than "Jarvis". The model takes 2.6 MB, and the assets area has room (8 MB, 1.3 MB used). Speed is checked on the board.
- **Tha's own voice can wake it**, because the wake word is on while it speaks and the board has no echo cancelling. Checked with long answers.
- **Italian accent on an English model.** More spellings help; a lower threshold helps too but adds false wake-ups.
- **A ring can cover the voice.** BOOT and the web page always stop it.

## Out of scope

Choosing the wake word from the web page, sending the wake word audio to the server, changing the name of the assistant.
