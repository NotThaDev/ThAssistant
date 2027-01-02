# A wake word that works at the first try

Goal: Tha wakes at the first "Ehi Thavis" almost every time, and the question can follow at once, without waiting for a sound.

Continues [step 5](step-5-wake-word.md), whose trial by voice was never measured. Found by the user on 30 December 2026, during the board trial of the [faster answers](answer-speed.md).

Status: the wake word part was approved by the user on 31 December 2026; the History page (task 3) was added at the user's request, details to confirm.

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
- **MultiNet stays**, with the new settings, after the [second measurement](#second-measurement-with-the-users-voice). xiaozhi-wake is dropped without a trial by voice, because it was too far behind.

- **The History page shows how well Tha works in daily use**, with wake-ups, missed ones and right answers, and gets a clearer layout. See "Statistics in the History page".

Proposed here:

- **Record from the moment of the wake word.** The microphone goes on while the connection opens, and the sound waits in the board's memory. The queue that exists holds 2.4 seconds and drops the oldest audio when it is full; while the audio waits it must hold more, about 5 seconds, and keep the beginning. It is sent right after the message that tells the server to listen.
- **The sound plays at once**, not after the connection: it tells the user that Tha heard. The microphone hears it too, so the trial compares with and without it. If it spoils the first words, it goes away and only the face answers.
- **Measure before choosing the level, the threshold and the interval.** The user's real voice is recorded once and played back to MultiNet on the board with many settings, so the user does not repeat the word for each try.
- **If the false wake-ups are too many in daily use**, stop and decide with the user. The next choice is a model trained for this phrase, see "Other engines".
- **A question with only the wake word is not a question.** With the microphone on from the start, the server may hear the end of "Ehi Thavis" and then a pause: it must go on listening, not answer.

## Other engines

| Engine | For | Against | In this plan |
|---|---|---|---|
| **MultiNet**, today | Already on the board; 19 of 20 with clean synthetic voices in step 5 | Starts again at a fixed interval; can only be measured on the board | **Chosen** |
| [xiaozhi-wake](https://github.com/78/xiaozhi-wake) | Listens without interruption, takes the word as sounds, no training, MIT, 0.5 MB. Made by the author of our base firmware, which includes it from version 2.7 | Published on 29 December 2026. Its author advises at least 2 words and 6 sounds: "Davis" is 1 word with 5 | Measured and dropped |
| [LiveKit WakeWord 2](https://livekit.com/blog/livekit-wakeword-2) | A model trained for this word only | An account and a cloud service for the synthetic voices, about 146 kB of internal RAM | Next choice, if MultiNet is not enough |
| [WakeNet](https://github.com/espressif/esp-sr/issues/88), made by Espressif | Free, same engine as "Jarvis" | A public request, no promised date | Next choice, if MultiNet is not enough |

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
- MultiNet did not hear these clips, so this table does not say which engine is better. The next measurement does.

## Second measurement, with the user's voice

Done on 31 December 2026. The user said "Ehi Thavis" 22 times at 1 metre and 21 at 2 metres, then 10 normal sentences, through the microphone of the board. MultiNet heard the recordings on the board, xiaozhi-wake on a Mac. For MultiNet the same recordings started at 2 to 4 different moments, because the result depends on where the word falls in the interval: the table adds them up.

| Engine and settings | 1 metre | 2 metres | False matches |
|---|---|---|---|
| MultiNet as before: `davis`, threshold 0.20, 3 seconds | 27% | 35% | Not measured again |
| **MultiNet: `hey davis`, 0.03, 6 seconds, level raised 30 times** | **95%** | **96%** | 16 |
| The same, threshold 0.04 | 91% | 88% | 5 |
| The same, threshold 0.05 | 85% | 77% | 1 |
| xiaozhi-wake, best setting found | 59% | 43% | 2 |

The false matches are counted on 12 minutes of continuous synthetic speech for MultiNet and 14 for xiaozhi-wake. On the 10 sentences of the user this MultiNet setting has none.

- **The threshold and the phrase were the main cause.** MultiNet recognizes the phrase, but its score is almost always under 0.12: with a threshold of 0.20 it was thrown away.
- **An interval of 6 seconds** loses fewer words than 3. With 9 seconds nothing more is gained.
- **Raising the level does not find more words**, but lowers the false matches: at 0.03, from 21 to 9 in the same 7 minutes.
- **`ehi davis` is never recognized** and `a davis` less often: `hey davis` is how MultiNet has to be told "Ehi Deivis".
- **The probable misses can be counted**: with a threshold of 0.01, and the matches under 0.03 filtered in our code, no word is lost (tried with the interval of 3 seconds).
- **First trial by voice, 2 January 2027, threshold 0.03**: every "Ehi Thavis" worked, but Tha woke up by itself when people were talking: six times in under 3 minutes, five of them with a score under 0.04. The threshold is now 0.04.
- **Open: the false wake-ups.** 16 in 12 minutes of talk is far from 1 a day. Synthetic speech without pauses is a hard test, so only daily use tells the real number.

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

## Statistics in the History page

Today the page is one long column of cards, 50 at a time, all alike. A question that failed is not saved at all, and nothing about the wake-ups is.

### What is counted

| Number | How it is known | Limit |
|---|---|---|
| **Wake-ups** | The board tells the server each time it hears the wake word. The protocol has the message, but our firmware does not send it: it must be turned on | From the new firmware only. BOOT and the web page do not count |
| **Without a question** | A wake-up after which no question arrives before Tha stops listening | A false wake-up, or the user said nothing. Stopping the timer or an answer by voice is counted apart, not here |
| **Probable misses** | The engine heard something close to the wake word, under the threshold, and a real wake-up came within 10 seconds: the user had to repeat | A word that left no score at all cannot be counted by anyone. The page says "probable". |
| **Right answers** | The user marks an answer right or wrong on the page. The percentage is on the marked ones, with their number next to it | Tha cannot know by itself if an answer is right, so nothing is guessed |
| **Failed questions** | Speech to text, the model or the network gave an error | From now on only |
| **Answer time** | From the end of the question to the first sound, already measured for the log | From now on only |

The conversations already saved stay visible and can be marked. Their wake-ups and times are not known, and the page does not show them as zero.

### Layout

- **Top**: the period (today, 7 days, 30 days) and four tiles: wake-ups, probable misses, right answers, median answer time.
- **Middle**: wake-ups by day, with and without a question, in the same chart style as the Usage page.
- **Bottom**: the conversations, grouped by day. Each one is a single row: time, question, AI or Local, right, wrong or failed. A click opens the whole answer, the tools used and the two buttons to mark it: next to the list on a computer, under the row on a phone. Filters: all, not marked, wrong, failed.

### Data

- New table `wakeups`: board, time, engine, number of near misses in the 10 seconds before (empty if the engine cannot tell), and what followed: a question, nothing, or a timer or an answer stopped. A question counts as soon as speech to text gives a text, also if the user then interrupts the answer. A question written on the web page does not count.
- New columns in `messages`, on the row of the question: `rating` and `seconds`. `seconds` is written when the first sound has been sent. A failed question is saved with source `failed` on its row, with an empty text if speech to text was what failed. The query that builds the conversation for the model leaves these rows out before it counts its limit.
- No audio is saved. A near miss is only a number.

## Changes

| File | Change |
|---|---|
| `firmware/xiaozhi.patch`, `application.cc` | On the wake word, in this order: empty the queues, start the voice processing, play the sound. The order matters, because starting the voice processing clears the sounds. The pause of 0.12 seconds for the microphone is skipped, because it is already on. A flag `hold_audio_` stops the main loop from taking audio out of the queue, or it would try to send it before the connection exists and throw it away. The code that starts listening always runs when the flag is set, sends the "listen" message, does not start the voice processing again, clears the flag and wakes the loop up. Going back to idle for any reason, such as an error, a disconnection or a cancel, clears the flag and the queue |
| `firmware/xiaozhi.patch`, `audio_service` | The queue holds about 5 seconds instead of 2.4. While the audio waits it refuses new audio when it is full, instead of dropping the oldest |
| `firmware/xiaozhi.patch`, `custom_wake_word.cc` | The interval becomes 6 seconds. The level is raised in `FeedSamples`, before MultiNet only, up to 30 times and less when the sound is loud, so that a voice near the board is not clipped. The other settings, such as the gain of the chip, would change the audio for the server too |
| `firmware/boards/tha-freenove-2.8/config.json`, `scripts/build_default_assets.py` in the patch | "Ehi Thavis" as the word shown, `hey davis` as the phrase, threshold 0.04, interval of 6 seconds |
| `server/app/intents.py`, `session.py` | "Ehi Thavis" is accepted before a command, like "Thavis" today. A text with only the wake word, also misheard, is treated like a noise. Audio that arrives while the server writes down a text is kept: if that text was a noise or only the wake word, the kept audio goes into the next listening. Today it is thrown away, and with a burst it could be the question itself |
| `firmware/xiaozhi.patch`, wake word engine and `application.cc` | The board sends the message of the wake-up, `listen` with state `detect`, in every case: idle, during an answer, with the timer ringing. It carries the name of the engine and the near misses of the last 10 seconds. One is counted for each peak of the score, and those in the 2 seconds before the wake-up are ignored, because they are the same word. The audio of the wake word is still not sent. xiaozhi-wake already keeps its best score under the threshold; MultiNet must run with a lower threshold and be filtered in our code |
| `server/app/db.py`, `session.py`, `api.py` | The table and columns above, the statistics of a period, the filters of the history and the request that marks an answer, all behind the login |
| `server/web/src/pages/history.tsx`, `components/turn.tsx` | The new layout. Tiles and chart are the ones of the Usage page, moved to shared components where needed |
| `docs/` | `firmware.md`, `voice-server.md`, step 5 and the roadmap |

The server gets the waiting audio in a burst, faster than real time. It counts the silence from the audio itself, not from the clock, so the end of the question does not change; a test proves it.

## Tasks

Each one ends with a check. Tasks 1, 4 and 7 need the user and the board, task 2 only the board. Tasks 3 and 4 are a PR each.

1. **Done. Record the user**, about 5 minutes. With a temporary server that saves the audio: "Ehi Thavis" 20 times at 1 metre and 20 at 2 metres, then 10 normal sentences without it. The recordings stay on the user's computer, outside the repository, and are deleted when the PR is merged.
2. **Done, see the [second measurement](#second-measurement-with-the-users-voice). Measure on the board**, with the USB cable and no work for the user. A test firmware reads the recordings from a part of the assets area written for the test, and plays them to MultiNet one after the other without pauses, as it would hear them live, starting at different moments of the interval. It uses a threshold near zero, because MultiNet gives a score only for what passes the threshold, and logs every score. Compared: level raised 1, 4, 10 and 30 times; interval of 3 seconds and longer; "hey davis", "ehi davis" and "a davis". First one run with today's settings: if it recognizes almost every word, unlike real life, the recordings do not represent the microphone, and the method changes before going on. The normal firmware and assets are then installed again. False matches are counted on the 10 sentences and on new synthetic speech.
   The same recordings go through xiaozhi-wake on the computer, with the same levels, several thresholds and several ways to write the sounds of "Ehi". The author says that the result is identical to the one on the chip.
   For the probable misses, MultiNet is also measured with a lower threshold and the filter in our code: each match under the threshold clears its memory, and this could lose the real word. If it recognizes fewer words this way, the count is not done with MultiNet and the page says "not available".
   The result is a table, with the best settings of each engine.
3. **History page**, server and web:
   1. A mock-up of the page, light and dark, on a computer and on a phone. **Stop: the user approves the look.**
   2. Server, with tests: a wake-up with and without a question, near misses, a failed question that never reaches the model, the statistics of a period, marking an answer and changing the mark, old rows without the new data.
   3. Web page, with tests, then checked in the browser with invented data.
   With today's firmware the page works, and shows the wake-ups as not available until the board sends them.
4. **The new settings of MultiNet, in a PR of their own, and the trial by voice.** This task can come before task 3: the user asked for the new wake word at once.
   1. Firmware with "Ehi Thavis" and the settings above; "Ehi Thavis" accepted by the server in front of a command; docs.
   2. With the user: "Ehi Thavis" 20 times at 2 metres and once very near the board, then normal use. If Tha wakes up by itself too often, the threshold goes to 0.04. When the History page is ready, it counts the wake-ups, the ones without a question and the probable misses; until then the user does. The words said right after the wake word are still lost, because that part comes in task 5.
   3. Once the board tells the server about each wake-up, ten of them, while idle, during an answer and with the timer ringing, must all be on the History page.
5. **Firmware**: the message of each wake-up with the near misses, and the audio kept from the wake word on. `./install.sh --build-only` passes. The kept audio is done, in a PR of its own; the message belongs to the History page.
6. **Done. Server**, with tests: only the wake word; the wake word, a pause of 0.9 seconds and then the question, all in one burst; the wake word and a question together.
7. **On the board, with the user**: the numbers of "Done when", 10 questions in one breath with the sound and 10 without (volume at 0 from the Board page, and the questions read in the History page), a wake-up during an answer, one with the timer ringing, the server off while waking, the connection cut while waking. Free memory is compared with today.
8. **Docs**, with the new wake word everywhere, and step 5 closed in the roadmap if the numbers are reached.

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
- **The numbers of the page can mislead** when they are few or the user marks only the wrong answers. That is why the number of marked answers is always shown.
- **The live server runs a version with other open PRs.** For the trial, the History page is joined to that version, and the user confirms before it is replaced.
- **More memory** for the queue, in PSRAM: 5 seconds are 83 packets, and each one keeps the whole buffer of the encoder, not only the compressed audio. How much it is must be measured on the board.
- **The patch grows.** It is tied to one version of xiaozhi, as today.

## Out of scope

- A model trained on purpose, and a request to Espressif: both wait for the daily use after task 4.
- **A check on the server**: the board wakes more easily and speech to text throws away what is not "Ehi Thavis". It would allow a lower threshold, but sends more audio of the room to the server. To consider if the only problem left is the false wake-ups.
- A connection that stays always open. It would save up to about 1 second, but with the audio kept the user can already speak at once.
- "Thavis" alone as the wake word, replaced by "Ehi Thavis".
- Tha judging its own answers with the model: more requests, and not reliable.
- Search in the history, export, and deleting conversations.
- BOOT and the web page, which have the same wait: nobody speaks while pressing a button, so they stay as they are.
- The wake word said during an answer: the connection is already open, so only the end of the sound is waited for, as today. The new settings help to recognize it.
- Raising the level of the audio for the server: measured, it does not help speech to text.
