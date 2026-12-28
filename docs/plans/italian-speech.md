# Understanding spoken Italian

Goal: Tha understands Italian sentences clearly better than today, also when its voice and answers are in English.

Status: done. Tried on the board with 5 questions in `auto`; with Italian chosen, only on the recordings. The final choice is in "Results on real recordings".

## What happens today

- The language is guessed for each sentence, without looking at the voice language. A wrong guess turns Italian speech into English words: "You're on it, son."
- Whisper runs as `small`, `beam_size=1`, no prompt, on 4 threads (the library's default).
- On the board, sentences last 1.3 to 2.6 s and take 1.1 to 2.3 s to transcribe.
- The recording level is not known: audio is never stored and the level is not logged.

## Decisions

- **New setting "Language you speak"**: `auto`, `it` or `en`, saved as `speech_language`. The default is `auto`: the language is still guessed as before. With `it` or `en`, the language is not guessed. If the setting cannot be read, `auto` is used.
- **"Language" becomes "Tha's language"** in the page, because two settings called "language" would be confusing. Its API name, `language`, stays.
- **A fixed language has a cost:** with Italian chosen, English sentences are written down badly. The page says so under the setting.
- **The prompt is used only for Italian**, chosen or guessed, so it cannot disturb English.
- **Model, beam, prompt and threads are constants in `stt.py`**, chosen from the measurements, not settings.
- **Real recordings decide.** Synthetic voices are too clean: they only discard bad candidates before the user records.
- **No AI step that rewrites the transcript.**

## Results on real recordings

30 sentences said once by one person to the board, at the usual distance. The answers and the commands were switched off while recording.

| Options | Sentences correct | Commands recognized | Median time |
|---|---|---|---|
| Before: `small`, guessed language | 12 of 30 | 12 of 20 | 1.0 s |
| `small`, Italian, beam 5, prompt | 14 | 15 | not measured alone |
| The same, level raised | 16 | 15 | 0.9 s |
| `medium`, Italian, prompt, level raised | 22 | 18 | 2.6 s |
| `large-v3-turbo`, Italian, prompt, 8 threads | 27 | 20 | 2.8 s |
| The same, 15 s window | 25 | 19 | 1.4 s |
| The same, 10 s window | 21 | 16 | 0.9 s |
| **Chosen: 20 s window, beam 5** | **25** | **20** | **1.9 s** |
| Chosen, in `auto` | 25 | 20 | 2.1 s |

- **Chosen because** it is the most accurate option that adds less than 1 second.
- **The window:** Whisper always reads 30 seconds, mostly silence. Shorter speech now gets 20 seconds; longer speech still gets 30. At 10 seconds it repeats words without end.
- **The level is very low**, with peaks around 1% of the maximum. Raising it gained 2 sentences with `small` and none with `large-v3-turbo`, so it is not raised.
- **The same sentence said twice in one question is written once.** Different sentences are all kept.
- One voice and 30 sentences: a difference of 1 or 2 sentences can be chance.

## Results on synthetic voices

Measured first, to choose what to try on the real recordings.

60 Italian clips, 30 sentences in two macOS voices, with added echo and noise. They compare the options; they do not say how many real sentences will be right.

| Options | Sentences correct | Commands recognized | Wrong words |
|---|---|---|---|
| Before: `small`, guessed language | 15 of 60 | 13 of 40 | 66% |
| Italian fixed | 17 | 16 | 52% |
| Italian, no retries | 16 | 15 | 56% |
| Italian, no retries, beam 5 | 20 | 18 | 45% |
| Italian, no retries, prompt | 24 | 21 | 41% |
| Italian, no retries, level raised | 18 | 16 | 46% |
| Italian, no retries, without `speech_only` | 15 | 14 | 51% |
| Italian, no retries, beam 5, prompt | 27 | 23 | 36% |
| `medium`, no retries | 31 | 22 | 32% |
| `large-v3-turbo`, no retries | 34 | 26 | 24% |
| `large-v3-turbo`, no retries, prompt | 41 | 31 | 22% |

- **The guess was wrong for 19 of 60 clips**: "Che tempo fa?" became "Get them for back".
- **Whisper tried unclear sentences up to 6 times**, which took up to 28 seconds. One attempt loses 1 sentence of 60.
- **The prompt helps mostly the commands.** On the free questions, `small` stays at 5 of 20 and `large-v3-turbo` gets 10.
- **The level alone gains 2 sentences**, too few to decide without real recordings. `speech_only` stays: without it, Whisper invented text on 3 of 5 noise clips.
- **English is not worse**: 16 clips in `auto`, none taken for Italian.

Time for 12 clips, one run at a time in Docker on a Mac that was also doing other work, so the numbers are approximate:

| Options | Median | Slowest | Memory of the process |
|---|---|---|---|
| Before | 2.3 s | 28.3 s | 1.1 GB |
| `small`, beam 5, prompt | 1.8 s | 2.8 s | 0.7 GB |
| `small`, beam 5, prompt, 8 threads | 2.6 s | 4.3 s | 0.7 GB |
| `large-v3-turbo`, prompt, 4 threads | 4.0 s | 4.2 s | 1.7 GB |
| `large-v3-turbo`, prompt, 8 threads | 3.4 s | 3.7 s | 1.7 GB |

## Tasks

### 1. Measure

Done with a script and recordings kept outside the repository. Nothing in the app changes.

**Sentences.** 30 Italian ones: 20 usual commands (time, weather with city and day, timers, sleep, dashboards) and 10 free questions. At least 15 of the 30 must not share their wording with the prompt, otherwise the prompt looks better than it is. Add 5 English sentences and 5 clips with noise and no words, to catch invented text.

**Recordings**

1. Synthetic: macOS Italian voices and Kokoro, clean and with noise and a lower level.
2. Real: the user says the 30 sentences to the board, from the usual distance. About 10 minutes, at a time the user chooses, because the board is also used for the wake word trial. The user's server runs for that time with a temporary override, never committed, that saves each question as a WAV **before** `speech_only`. It is then restored and checked with `/health`. The sentences appear in the history, and the commands really run.

Recordings stay on the user's computer, outside the repository, and are deleted when the PR is merged.

**Comparisons**, one change at a time, always on the same recordings through the server's own `speech_only`:

| Step | Compared |
|---|---|
| Language | guessed, or fixed to Italian. Count the wrong guesses |
| Beam | 1 and 5 |
| Prompt | none, or a short one with the usual commands |
| Model | `small`, `medium`, `large-v3-turbo`, all int8 |
| Threads | 4 and 8 |
| Level | as recorded, or raised to a fixed peak. Log peak and RMS of each recording |
| Silence filter | with and without `speech_only`, to see if it cuts words |

"Today" means guessed language, `small`, beam 1, no prompt, 4 threads. Runs use their own Docker project and models volume, and each timed clip starts without a cached encoder pass.

**Results for each combination:** sentences fully correct (ignoring capitals and punctuation, digits and number words count as equal), commands where `intents.match` gives the expected command, word error rate, invented text on noise, median and slowest time, memory. Times are measured in Docker with no other heavy work, after one warm-up run.

**How to choose:**

1. At least 27 of the 30 real sentences correct, or at least half of today's errors gone.
2. Median time at most 1 second more than today, on the same recordings.
3. No more invented text on noise than today, and English no worse.
4. Among those that pass, the fastest. Level correction and prompt stay only if they gain at least 2 sentences.

If nothing passes, stop and show the numbers to the user.

### 2. Server

| File in `server/` | Change |
|---|---|
| `app/config.py` | `SPEECH_LANGUAGES` and `get_speech_language()`, like `get_language()` |
| `app/stt.py` | `transcribe(audio, language)`: `auto` guesses as today, otherwise the given language. The measured model and options |
| `app/session.py` | `_answer` reads the setting and passes it. A change works from the next question |
| `app/api.py` | `speech_language` in `GET` and `PUT /api/settings`, refused if not one of the three values |
| `app/audio.py` | Level correction, only if task 1 supports it |

Tests: default, saved, invalid and unreadable setting; API accepts and refuses values; the session passes the setting while the voice stays English; a fixed language never calls `_detect_language`; Italian speech with `it`. The new argument also goes in `test_session.py` (the fake `transcribe`, the `slow` one and the arguments of the cancelled call test) and in the calls in `test_speech.py`.

A larger model also means a larger first download and more memory: check the CI time (limit 30 minutes) and write the size in the README.

### 3. Web page

In `web/index.html` and `web/app.ts`: the new select under "Tha's language", with its hint and error, included in loading, unsaved changes and saving.

PR #35 replaces this page with React and its Settings page is not built yet. This work starts from `main`, so it does not wait for it. A note for that session lists what to port: the field, its texts, its type and its place in `isDirty` and `buildUpdate`.

### 4. Check and document

1. Tests and Docker build.
2. Browser: load, change, save, reload, unsaved changes, 1280 px and 375 px, light and dark.
3. The recordings again, on the final build: before and after, with the added time.
4. On the board: Italian speech, English voice, 10 sentences.
5. Update `docs/voice-server.md` (speech to text, current limits, results), and the README if download or memory change.
6. Open the PR. The user merges it.

## Errors

| Problem | What happens |
|---|---|
| The setting cannot be read | `auto`, with a warning in the log |
| A value that is not in the list | `422`, and the page marks the field |
| The model cannot be downloaded at the first start | The server does not start, as today; the log says why |

## Out of scope

- Wake word, firmware and `intents.py`, which belong to step 5. Commands transcribed correctly but not recognized are listed for that step.
- Speech recognition on other services, or on a GPU.
- Better guessing in `auto`.
