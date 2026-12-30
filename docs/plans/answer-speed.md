# Faster answers

Goal: Tha starts to speak much sooner after the user stops, without understanding less.

First part of "Animations and improvements to Tha" in the [roadmap](../roadmap.md). Expressions and personality are separate parts, with their own plans.

Status: to approve.

## Where the time goes today

Nine spoken questions to the real board, from the log of the server (Docker on a Mac with an M5 chip). The first row comes from the 30 recordings of [italian-speech.md](italian-speech.md), played again through the server's own code.

| Part | Time | Share |
|---|---|---|
| Waiting, to be sure that the user has finished | 0.9 s | 20% |
| Speech to text | 2.3 s | 50% |
| Language model | 0.6 s | 13% |
| First sentence of the voice, and the rest | 0.8 s | 17% |
| **Total** | **about 4.5 s** | |

## What was measured

30 real recordings, language guessed (`auto`).

| Speech to text | Sentences correct | Commands recognized | Median time |
|---|---|---|---|
| Today: Docker, beam 5 | 25 of 30 | 20 of 20 | 2.2 s |
| Docker, beam 1 | 25 | 20 | 2.1 s |
| Directly on the Mac, processor, 8 threads | 8 of 10, only 10 tried | not measured | 2.4 s |
| **Directly on the Mac, graphics chip** | **24** | **19** | **0.3 s** |

- **A difference of 1 sentence can be chance**, but the lost command must be looked at before the merge.
- **Docker on a Mac cannot use the graphics chip.** The fast row needs the server to run directly on the Mac, which `process-compose` already does for development.
- **The voice is faster too**: a sentence of 50 characters takes 0.7 s directly on the Mac and 1.1 s in Docker. One run each, on a busy computer.
- **Starting speech to text after 300 ms of silence**, while the server still waits for the 800 ms, saves 0.5 s in Docker. No recording started too early, but they are sentences read aloud: normal speech has more pauses.

## Decisions

Proposed here:

- **Speech to text starts at the first pause of 300 ms.** The question still ends after 800 ms, so Tha does not interrupt more than today. If the user goes on speaking, the early text is thrown away.
- **A second voice detector looks for pauses of 300 ms**, and both check every 120 ms instead of 240. The one that starts and ends the question keeps its 800 ms: with 300 ms there too, a user who speaks again after 600 ms could be cut off.
- **On a Mac with Apple silicon, outside Docker, Whisper uses the graphics chip** (`mps`, `float16`). No setting: the server chooses by itself. If the chip fails while loading, it uses the processor and writes a warning.
- **Docker stays the normal way to install Tha.** There only the early start helps.
- **No smaller model and no shorter wait.** `small` understood 14 of 30 sentences, and a shorter wait cuts people who think while they speak.

## Expected result

Estimates from the measurements above, to be confirmed on the board.

| | Today | Docker, after | Directly on the Mac, after |
|---|---|---|---|
| Waiting | 0.9 s | 0.8 s | 0.8 s |
| Speech to text, after the wait | 2.3 s | 1.8 s | 0 s |
| Language model | 0.6 s | 0.6 s | 0.6 s |
| Voice | 0.8 s | 0.8 s | 0.5 s |
| **Total** | **4.5 s** | **4.0 s** | **1.9 s** |

## Flow

```mermaid
flowchart TB
    A["Audio from the board"] --> P{"300 ms of silence?"}
    P -->|no| A
    P -->|yes| T["Start speech to text"]
    T --> M{"The user speaks again?"}
    M -->|yes| X["Throw the text away"] --> A
    M -->|"no, 800 ms of silence"| R["Wait for the text, if not ready"]
    R --> L["Command or language model"] --> V["Voice"]
```

## Files in `server/`

| File | Change |
|---|---|
| `app/audio.py` | `EndOfUtterance`: a second detector call, with 300 ms, sets only the new `pause`: the absolute sample where the speech ended, or `None` while the user speaks. `CHECK_EVERY` becomes 0.12 s |
| `app/session.py` | `_on_audio` starts the early transcription; `_end_utterance` hands it to the turn; `_answer` waits for it |
| `app/stt.py` | `load()` chooses the device, runs one warm-up and falls back to the processor. The warm-up calls the model directly on zeros and reads the result: `_transcribe` returns before the model when there is no speech |
| `requirements.txt` | `ctranslate2==4.9.5`, the version measured on the graphics chip |
| `tests/test_session.py` | `FakeEOU` gets `pause` |

## Rules

1. One early transcription at a time. The turn uses it only if `pause` is not `None` and the speech still ends at the same point, within 0.1 s. Otherwise it is cancelled, and the next pause starts a new one. A question closed by the 30-second limit while the user speaks is transcribed as today.
2. It is also cancelled in `listen()`, `ask()`, on an abort and on a disconnection. Cancelling always clears the reference too, so no turn waits for a cancelled task. If the turn that received it is cancelled, it is cancelled with it.
3. The early audio is a copy with 800 ms of zeros at the end, so that a short noise is dropped as it is today. The task reads the spoken language setting by itself.
4. A cancelled transcription that waits for the lock never runs. One already running cannot be stopped, so the next one waits for it: in Docker a wrong start can delay that answer by up to 2 s. The log counts them.
5. In `manual` mode the button ends the question: no early start.
6. The turn starts at the same moment as today, so the thinking face, the idle timeout and the handling of noise do not change.
7. The log keeps `stt=` as the time that the user waits for the text, and adds `early=` with the number of early starts thrown away.

## Errors

| Problem | What happens |
|---|---|
| The early transcription fails | The turn gets the error and Tha says the usual sentence. If it was thrown away, only a line in the log |
| The graphics chip fails while loading | The processor, with a warning in the log |
| The graphics chip fails later | The usual error sentence for that question |
| Pauses in normal speech cause many wrong starts | Seen in `early=`. If more than 1 question in 5 has one, raise 300 ms to 400 |

## Tasks

1. **`audio.py`**, with tests: a pause of 300 ms is reported and does not end the question, more speech clears it, speech that starts again after 700 ms is not cut, a short noise does not become a question, 800 ms ends it.
2. **`session.py`, start and use**, with tests: the early text is used and transcribed once; speech after the pause throws it away; no early start in `manual`.
3. **`session.py`, cancel and errors**, with tests: a new listen, a written question, an abort and a disconnection cancel it and leave no task; its error reaches the user, or only the log if it was thrown away.
4. **`stt.py` and `requirements.txt`**, with tests: device for Mac and Linux, fallback when loading or the warm-up fails.
5. **Recordings again** on the final code, in Docker and directly on the Mac: at least 24 of 30 sentences and 19 of 20 commands. Look at the command lost on the graphics chip.
6. **On the board**: 10 questions in Docker and 10 directly on the Mac, some with a pause in the middle. Write the times here.
7. **Docs**: `voice-server.md` (steps, limits), `README.md` (running directly on the Mac is faster), `roadmap.md`.

Tests, Docker build and a browser check of the Status page close the work.

## To decide

**How the user's own server runs every day.** Directly on the Mac is the only way to get under 2 seconds. With `process-compose` today the page is on port 5173 instead of 8000, the server stops with the terminal, and the first start downloads the speech model (1.6 GB).

## Out of scope

- **Reading the answer while the model writes it.** The whole answer takes 0.6 s, so little is left to gain. Look at it again with a slower model.
- **Speech to text on an external service**: voice recordings stay at home.
- **Starting the server at login, or a page on port 8000 without Docker**, unless decided above.
- **A graphics card on Linux.**
