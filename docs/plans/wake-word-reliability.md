# A wake word that works at the first try

Goal: Tha wakes at the first "Ehi Thavis" almost every time, and the question can follow at once, without waiting for a sound.

Continues [step 5](step-5-wake-word.md), whose trial by voice was never measured. Found by the user on 30 December 2026, during the board trial of the [faster answers](answer-speed.md).

Status: to approve.

## The two problems

**1. The words right after "Thavis" are lost.** From the code of the firmware, when Tha is idle:

1. MultiNet, the engine that listens for the wake word, recognizes it. From here the audio is thrown away.
2. The board opens the connection to the server. A comment in the source says that this can take about 1 second.
3. Only then it tells the server to listen, waits another 0.12 seconds for the microphone, starts to send the audio and plays a sound of 0.5 seconds.

Everything said between 1 and 3 is thrown away. In the trial, the first wake-up was followed by 11 seconds in which the server heard no question.

**2. "Thavis" often does not wake the board.** The cause is not measured yet. There are three suspects:

- **MultiNet starts again every 3 seconds.** It is made to listen for one command and then give up, so it clears its memory at a fixed interval. A "Thavis" said across that moment is cut in two. If the word lasts 0.6 seconds, this alone would lose about 1 in 5.
- **The sound is almost silent.** In the 30 recordings made with this board, the median peak is 0.8% of the maximum. The microphone chip is already at 30 dB of gain, and nothing raises the level before MultiNet.
- **The threshold, 0.20, was chosen with synthetic voices at a normal level.** The microphone was not part of that measurement.

A word that is not recognized leaves no trace in the log, so nobody knows how close it came.

## Decisions

Decided by the user on 31 December 2026:

- **The wake word becomes "Ehi Thavis"**, said "Ehi Deivis", with either engine. It replaces "Thavis" alone, chosen in step 5: a longer phrase is easier to recognize.
- **The user tries both engines by voice** on the board and chooses. The measurements prepare the settings and stand next to the choice, they do not make it.

Proposed here:

- **Record from the moment of the wake word.** The microphone goes on while the connection opens, and the sound waits in the board's memory. The queue that exists holds 2.4 seconds and drops the oldest audio when it is full; while the audio waits it must hold more, about 5 seconds, and keep the beginning. It is sent right after the message that tells the server to listen.
- **The sound plays at once**, not after the connection: it tells the user that Tha heard. The microphone hears it too, so the trial compares with and without it. If it spoils the first words, it goes away and only the face answers.
- **Measure before choosing the level, the threshold and the interval.** The user's real voice is recorded once and played back to MultiNet on the board with many settings, so the user does not repeat the word for each try.
- **Two engines are compared on the user's recordings**: MultiNet, used today, and xiaozhi-wake. Each one gets its best settings before the trial by voice. If neither reaches the numbers below, stop and decide with the user, as step 5 says. See "Other engines".
- **A question with only the wake word is not a question.** With the microphone on from the start, the server may hear the end of "Ehi Thavis" and then a pause: it must go on listening, not answer.

## Other engines

| Engine | For | Against | In this plan |
|---|---|---|---|
| **MultiNet**, today | Already on the board; 19 of 20 with clean synthetic voices in step 5 | Starts again every 3 seconds; can only be measured on the board | Compared |
| [xiaozhi-wake](https://github.com/78/xiaozhi-wake) | Listens without interruption, takes the word as sounds, no training, MIT, 0.5 MB. Made by the author of our base firmware, which includes it from version 2.7 | Published on 29 December 2026. Its author advises at least 2 words and 6 sounds: "Davis" is 1 word with 5 | Compared, on the computer |
| [LiveKit WakeWord 2](https://livekit.com/blog/livekit-wakeword-2) | A model trained for this word only | An account and a cloud service for the synthetic voices, about 146 kB of internal RAM | Next choice, if neither engine is enough |
| [WakeNet](https://github.com/espressif/esp-sr/issues/88), made by Espressif | Free, same engine as "Jarvis" | A public request, no promised date | Next choice, if neither engine is enough |

### First trial of xiaozhi-wake

Done on 31 December 2026 on a Mac with version 0.2.3, the "small" model and the author's thresholds. **Synthetic voices only**: 9 Italian ones, two speeds, the word alone or followed by a question. The false matches are counted on 20 normal sentences and 16 built to sound close, read by the same 9 voices: 14 minutes of normal sentences.

| Sound | "Deivis" | "Ehi Deivis" | False matches of "Deivis" / "Ehi Deivis", normal sentences |
|---|---|---|---|
| Clean | 28 of 36 | 34 of 36 | 0 / 2 |
| Level and noise of the board | 1 of 36 | 11 of 36 | 0 / 0 |
| The same, level raised 30 times | 7 of 36 | 27 of 36 | 0 / 1 |
| The same, with a simulated echo of the room | 1 of 36 | 19 of 36 | 2 / 2 |

- **With "Thavis" alone it is not good enough** at the author's threshold (-1.90; -2.55 for the longer "Ehi Thavis"): 28 of 36 is under 18 of 20 even with clean sound, and the sentences built to sound close give 12 false matches in 7 minutes.
- **A lower threshold finds the word but wakes by mistake.** At -2.6 it finds 35 of 36 with clean sound, with 9 false matches in the normal sentences. At the level of the board, raised 30 times, it finds 25 of 36, with 10 false matches in the normal sentences and 32 in the close ones.
- **The level matters**: raising it helps, but does not bring back the results of the clean sound.
- **The pronunciation matters**: said the Italian way, "Davis" with an open A, the word is found 2 times out of 36 with clean sound. Given the Italian sounds, the engine finds 14.
- MultiNet did not hear these clips, so this table does not say which engine is better. The recordings of the user do.

## Done when

- At least 18 wake-ups out of 20 at 2 metres in a quiet room, and at most 1 false wake-up in a day of normal use, as decided for step 5.
- At least 9 of 10 questions said in one breath ("Ehi Thavis, che ore sono?") are understood in full.

## Flow

```mermaid
flowchart TB
    W["Ehi Thavis recognized"] --> M["Microphone on, audio waits on the board"]
    W --> S["Sound and awake face"]
    M --> C["Connection opens"]
    C -->|ready| L["Message: listen, then the waiting audio, then live audio"]
    C -->|failed| X["Throw the audio away, back to idle"]
    L --> Q{"Only the wake word?"}
    Q -->|yes| G["Go on listening"]
    Q -->|no| A["Answer"]
```

## Changes

| File | Change |
|---|---|
| `firmware/xiaozhi.patch`, `application.cc` | On the wake word, in this order: empty the queues, start the voice processing, play the sound. The order matters, because starting the voice processing clears the sounds. A flag `hold_audio_` stops the main loop from taking audio out of the queue, or it would try to send it before the connection exists and throw it away. The code that starts listening always runs when the flag is set, sends the "listen" message, does not start the voice processing again, clears the flag and wakes the loop up. Going back to idle for any reason, such as an error, a disconnection or a cancel, clears the flag and the queue |
| `firmware/xiaozhi.patch`, `audio_service` | While the audio waits, the queue holds about 5 seconds and refuses new audio when it is full, instead of dropping the oldest |
| `firmware/xiaozhi.patch`, `custom_wake_word.cc` | The level is raised in `FeedSamples`, before MultiNet only, by the measured amount and without clipping. The other settings, such as the gain of the chip, would change the audio for the server too |
| `firmware/boards/tha-freenove-2.8/config.json`, `scripts/build_default_assets.py` in the patch | "Ehi Thavis" as the word shown, and the measured threshold, interval and spelling |
| For the trial, kept only if the user chooses xiaozhi-wake: `firmware/xiaozhi.patch`, `config.json`, `scripts/build_default_assets.py` | `xiaozhi_wake.cc` of xiaozhi 2.7 brought to the version used today, in place of `CustomWakeWord` in the audio engine, with the same audio cache and list of words. The engine at a fixed commit, the model in the assets area, because the app area is almost full. The settings are the sounds of the word and the threshold, instead of spelling and interval. The engine ignores sounds with a peak under 250, about the median of this microphone: the limit is set to 0, or applied after the level is raised. Moving to xiaozhi 2.8 is a separate job |
| `server/app/intents.py`, `session.py` | "Ehi Thavis" is accepted before a command, like "Thavis" today. A text with only the wake word, also misheard, is treated like a noise. Audio that arrives while the server writes down a text is kept: if that text was a noise or only the wake word, the kept audio goes into the next listening. Today it is thrown away, and with a burst it could be the question itself |
| `docs/` | `firmware.md`, `voice-server.md`, step 5 and the roadmap |

The server gets the waiting audio in a burst, faster than real time. It counts the silence from the audio itself, not from the clock, so the end of the question does not change; a test proves it.

## Tasks

Each one ends with a check. Tasks 1, 3 and 6 need the user and the board, task 2 only the board.

1. **Record the user**, about 5 minutes. With a temporary server that saves the audio: "Ehi Thavis" 20 times at 1 metre and 20 at 2 metres, then 10 normal sentences without it. The recordings stay on the user's computer, outside the repository, and are deleted when the PR is merged.
2. **Measure on the board**, with the USB cable and no work for the user. A test firmware reads the recordings from a part of the assets area written for the test, and plays them to MultiNet one after the other without pauses, as it would hear them live, starting at different moments of the interval. It uses a threshold near zero, because MultiNet gives a score only for what passes the threshold, and logs every score. Compared: level raised 1, 4, 10 and 30 times; interval of 3 seconds and longer; "hey davis", "ehi davis" and "a davis". First one run with today's settings: if it recognizes almost every word, unlike real life, the recordings do not represent the microphone, and the method changes before going on. The normal firmware and assets are then installed again. False matches are counted on the 10 sentences and on new synthetic speech.
   The same recordings go through xiaozhi-wake on the computer, with the same levels, several thresholds and several ways to write the sounds of "Ehi". The author says that the result is identical to the one on the chip; a few recordings repeated on the board in task 3 prove it.
   The result is a table, with the best settings of each engine.
3. **Trial by voice, with the user: here the engine is chosen.** Two test firmwares, equal in everything but the engine, each with its best settings, on top of the version that the board has. xiaozhi-wake is built into the firmware for this. With each one the user says "Ehi Thavis" 20 times at 2 metres, then uses Tha normally for about half a day; the log counts the wake-ups, also the false ones. The words said right after the wake word are still lost in this trial, because that part comes in task 4: only the wake-up is judged.
   **Stop: the user chooses**, with the numbers of both next to the impression. The code of the other engine does not go into the PR.
4. **Firmware**: the chosen engine and settings, and the audio kept from the wake word on. `./install.sh --build-only` passes.
5. **Server**, with tests: only the wake word; the wake word, a pause of 0.9 seconds and then the question, all in one burst; the wake word and a question together.
6. **On the board, with the user**: the numbers of "Done when", 10 questions in one breath with the sound and 10 without, a wake-up during an answer, one with the timer ringing, the server off while waking, the connection cut while waking. Free memory is compared with today.
7. **Docs**, with the new wake word everywhere, and step 5 closed in the roadmap if the numbers are reached.

## Errors

| Problem | What happens |
|---|---|
| The connection fails | The waiting audio is thrown away and the face shows the error, as today |
| The connection takes more than 5 s | The beginning of the question is kept and the rest is cut. The log says it |
| The user says only "Ehi Thavis" | Tha listens for 10 seconds, as today |
| False wake-up | Tha listens for 10 seconds and closes, as today. The sentence said meanwhile reaches the server |

## Risks

- **More false wake-ups** with a higher level or a lower threshold. That is why the sentences without the wake word are part of the measurement.
- **The board's sound at the beginning of the question** can confuse speech to text.
- **Other open PRs change the firmware too**: updates over Wi-Fi, encryption for the board, control of the computer. The code starts from `main` after the user says which ones go first. The user's board must keep the version that it has, plus this change.
- **More memory** for the queue, in PSRAM: 5 seconds of compressed audio are a few tens of kB.
- **The patch grows.** It is tied to one version of xiaozhi, as today.

## Out of scope

- A model trained on purpose, and a request to Espressif: both wait for the trial of task 3.
- **A check on the server**: the board wakes more easily and speech to text throws away what is not "Ehi Thavis". It would allow a lower threshold, but sends more audio of the room to the server. To consider if the only problem left is the false wake-ups.
- A connection that stays always open. It would save up to about 1 second, but with the audio kept the user can already speak at once.
- "Thavis" alone as the wake word, replaced by "Ehi Thavis".
- BOOT and the web page, which have the same wait: nobody speaks while pressing a button, so they stay as they are.
- The wake word said during an answer: the connection is already open, so only the end of the sound is waited for, as today. The new settings help to recognize it.
- Raising the level of the audio for the server: measured, it does not help speech to text.
