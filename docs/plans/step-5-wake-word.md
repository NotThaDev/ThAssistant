# Step 5: wake word

> Since 31 December 2026 the wake word is "Ehi Thavis", with other settings: see [A wake word that works at the first try](wake-word-reliability.md).

Goal: "Thavis" wakes the board instead of "Jarvis", reliably and without waking up by itself. Builds on step 3.

## Decisions

Chosen by the user:

- **The wake word is "Thavis", said like "Davis"**: the Th sounds like a D. It is one word, fixed, not configurable. It plays on the user's nickname, Tha, and on Jarvis. Longer phrases ("Ehi Tha Bot", "Ehi NotTha", "Ehi MaryJay") were dropped because they are tedious to say every time.
- **The assistant is still called Tha.** Only the word that wakes it changes.
- **Done means:** at least 18 wake-ups out of 20 at 2 metres in a quiet room, and at most 1 false wake-up in a day of normal use.
- **If the trial fails, stop and decide with the numbers.** No second way is chosen in advance.

Proposed here:

- **MultiNet first**, with the English model `mn7_en`. MultiNet is Espressif's engine for spoken commands: it takes the word as text, so nothing has to be trained. The model is already in the sources we build (ESP-SR 2.4.7), xiaozhi can use it as a wake word, and its sound goes through the same cleaning as today's.
- **The model gets the word `davis`**, which it knows as an English word, not the invented spelling. One spelling is enough.
- **Threshold 0.20**, chosen with the first measurement below.

### Ways compared

| Way | For | Against |
|---|---|---|
| **MultiNet, `mn7_en`** | No training, only settings and a small patch | Made for commands, not for listening all day: false wake-ups are the main doubt |
| WakeNet model made by Espressif | Same engine as "Jarvis", [free on request](https://github.com/espressif/esp-sr/issues/88) | A public request and an agreement to accept, no promised date, Italian not in the list of languages |
| microWakeWord, trained by us | Full control | Only three Italian Piper voices to train on; a new engine to add; the ESP-IDF component found is GPL-3.0 and not updated since January 2025 |

## What changes

| File | Change |
|---|---|
| `firmware/xiaozhi.patch` | `scripts/build.py` accepts `--wake-word custom`: today it always turns the custom wake word off, whatever the board asks for. `application.cc` tells the server when the wake word was heard; today that message is compiled out, because it goes with the wake word audio, which we do not send |
| `firmware/boards/tha-freenove-2.8/config.json` | `CONFIG_SR_MN_EN_MULTINET7_QUANT`, `CONFIG_CUSTOM_WAKE_WORD`, `CONFIG_CUSTOM_WAKE_WORD_DISPLAY`, `CONFIG_CUSTOM_WAKE_WORD_THRESHOLD` |
| `firmware/install.sh` | `WAKE_WORD=custom` |
| `server/app/intents.py` and its tests | "Thavis" and "Davis", also in the ways Whisper may write them, are accepted before and after a command, like "Jarvis" today |
| `docs/firmware.md`, `docs/voice-server.md`, `README.md`, `docs/roadmap.md` | New wake word, results of the trial, status |

`tha_board.cc` and `tha_display.cc` do not change: button, web page and timer do not depend on the engine. As today, the wake word is off while Tha listens and on while it speaks, so it can interrupt an answer.

## Flow

```mermaid
flowchart TB
    M["Microphone"] --> A["Audio cleaning"]
    A --> N["MultiNet: is it "davis"?"]
    N -->|"below the threshold"| A
    N -->|"above the threshold"| R{"Timer ringing?"}
    R -->|yes| S["Stop the ring"]
    S --> L["Start listening"]
    R -->|no| L
```

## First measurement

Done on 27 December 2026 on the real board, before any test by voice. The clips were made with the Mac's synthetic voices and given to the model from the board's memory, so **the microphone was not part of it**. 20 clips of "Davis" (five Italian and two English voices, some at low volume, some followed at once by a question) and 63 seconds of Italian speech: normal talk, a common Italian name that sounds close, and sentences built to sound close.

| Threshold | "Davis" recognised | False matches: normal talk | Similar name | Similar sentences |
|---|---|---|---|---|
| 0.02 | 19 of 20 | 14 | 7 | 11 |
| 0.08 | 19 of 20 | 4 | 0 | 6 |
| **0.20** | **19 of 20** | **0** | **0** | **2** |
| 0.40 | 13 of 20 | 0 | 0 | 1 |

The same bench explained why the first phrases failed by voice: the model recognised them, but almost always with a score under 0.13, and the threshold was 0.20.

## Trial by voice

1. The user says "Thavis" 20 times at 2 metres in a quiet room. The serial log gives the score of each match; attempts not heard do not appear.
2. 30 minutes of normal speech, or an Italian video, near the board. The log gives the false matches.

**Stop: show the numbers to the user.** Under 18 out of 20, or with many false matches, the step does not go on without a decision: another threshold, a model made by Espressif ("Davis" is an English word, and English is among the languages it supports), or training a model.

## Errors

| Problem | What happens |
|---|---|
| The word is refused by the model | The board logs `invalid command` and never wakes by voice. Check the log at the first start; BOOT and the web page still work |
| Model missing from the build | The build stops with an error |
| The new firmware is worse than "Jarvis" | Install the previous version again with `./install.sh` from `main`: Wi-Fi and pairing are kept |

## Tasks

1. Patch, `config.json` and `install.sh`. `./install.sh --build-only` passes. **Done.**
2. First measurement and threshold. **Done.**
3. Install on the board and check the log: word accepted, free memory, no restarts. **Done.**
4. Trial by voice. From close up it works; the measured trial comes later, when the user can. **Stop: the user sees the numbers.**
5. Send the message to the server.
6. `intents.py` with its tests.
7. A day of normal use. The server logs `wake word detected` with the time once the board sends the message: compare it with the real uses. No USB cable is needed.
8. Docs, status in the README and the roadmap.

## Tests

- pytest: "Thavis", "Davis" and the ways Whisper writes them, before and after a command, in both languages; "Jarvis" is no longer needed but still accepted.
- `./install.sh --build-only` builds, also from a clean folder.
- On the board, with the user:
  1. 20 wake-ups at 2 metres, and the day of normal use
  2. a ringing timer stopped by voice; an answer interrupted by voice; no wake-up by itself during a long answer
  3. face and dashboards still smooth, answers not slower to start
  4. memory: free internal RAM and PSRAM compared with the "Jarvis" version
  5. BOOT and the web page still wake Tha

## Risks

- **False wake-ups**, because MultiNet is made to listen for a few seconds after a wake word, not all day. The word is short, and one minute of synthetic speech says little about a whole day: only the day of normal use answers this.
- **More memory and processor time** than "Jarvis". The model takes 2.6 MB of the assets area (3.7 of 8 MB used), and its pronunciation dictionary makes the app grow from 2.7 to 3.4 MB: 16% of the app area stays free. Speed is checked on the board.
- **Tha's own voice can wake it**, because the wake word is on while it speaks and the board has no echo cancelling. Checked with long answers.
- **Italian accent on an English model.** The word is said the English way; a lower threshold helps too but adds false wake-ups.
- **A ring can cover the voice.** BOOT and the web page always stop it.

## Out of scope

Choosing the wake word from the web page, sending the wake word audio to the server, changing the name of the assistant.
