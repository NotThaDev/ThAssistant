# Faster answers

Goal: Tha starts to speak much sooner after the user stops, also on a small home server without a graphics card, and understands as well as today.

First part of "Animations and improvements to Tha" in the [roadmap](../roadmap.md). Expressions and personality are separate parts, with their own plans.

Status: code written, approved by the user on 30 December 2026. Tried on the board: much more responsive for the user. Left: the user's opinion on the first cut of the voice.

## Where the time goes today

Nine spoken questions to the real board, from the log of the server (Docker on a Mac with an M5 chip). The first row comes from the 30 recordings of [italian-speech.md](italian-speech.md), played again through the server's own code.

| Part | Time | Share |
|---|---|---|
| Waiting, to be sure that the user has finished | 0.9 s | 20% |
| Speech to text | 2.3 s | 50% |
| Language model | 0.6 s | 13% |
| First sentence of the voice, and the rest | 0.8 s | 17% |
| **Total** | **about 4.5 s** | |

The server will move to a home computer with 16 GB of memory and a Ryzen 3 with 4 cores (probably a 3200G), without a graphics card. It is slower than the Mac, so the two parts that use the processor, speech to text and voice, matter even more there.

## What was measured

**Speech to text**, on the 30 real recordings, in Docker on the Mac:

| Model | Sentences correct | Commands recognized | Median time | Memory |
|---|---|---|---|---|
| Today: Whisper `large-v3-turbo`, 8 threads | 25 of 30 | 20 of 20 | 2.2 s | 1.7 GB |
| The same, 4 cores | not counted | not counted | 3.0 s | |
| **Parakeet TDT 0.6B v3, int8, 4 cores** | **25** | **19** | **0.2 s** | 1.1 GB |
| The same, 2 cores | 25 | 19 | 0.2 s | 1.2 GB |

- **Why Parakeet is faster:** Whisper always reads at least 20 seconds of audio, mostly silence. Parakeet reads only what was said.
- **It finds the language by itself.** Six English clips with synthetic voices were all correct, and it wrote nothing for 5 clips of noise.
- **The lost command** is "Dimmi l'ora", written "Dimmilo ora". The other mistakes are similar: "Quando è alto" for "Quanto è alto". In a run outside Docker, "Mostra il timer" became "Mostre il timer", so results change a little between computers.
- **Raising the level does not help**: 18 commands instead of 19.
- One voice and 30 sentences: a difference of 1 or 2 can be chance.

**The final code**, in Docker with 4 cores: 25 of 30 sentences, **20 of 20 commands**, median 0.14 to 0.16 s in two runs.

**Voice** (Kokoro), 4 cores on the Mac:

| First sentence | Time |
|---|---|
| "Certo!" | 0.3 s |
| "Certo, ci penso io." | 0.6 s |
| 50 characters | 1.1 s |

**Not measured: the Ryzen.** If each of its cores is 2 to 3 times slower than those of the Mac, which is a guess, Whisper would take 6 to 9 seconds, Parakeet about 0.5, and a sentence of 50 characters 2 to 3.

## Trial on the board

30 December 2026, Docker on the Mac, 11 spoken questions with an answer: **1.8 s on average from the end of the question to the voice, against 3.6 s before** (without the 0.9 s of waiting, in both). Speech to text took 0.2 to 0.5 s.

| Problem found | Cause | What was done |
|---|---|---|
| "Ferma il timer" written "Фермай таймер" | Parakeet took it for Russian | It may only write Latin letters. If nothing is left, the other text is kept, because the language model understands it |
| "Metti il volume al 100" written "al centro", and set to 50 | "cento" misheard | "Centro" counts as 100 for volume and brightness |
| "Metti il volume al 100" written "Metti il volo manciando" | Misheard | Nothing: too far from the command |
| What is said right after "Thavis" is lost, and "Thavis" often does not wake the board | The firmware: it records only after it has opened the connection and played the sound. The missed wake-ups are to be measured | Not here: it belongs to the [wake word](step-5-wake-word.md) |

## Decisions

Proposed here:

- **Parakeet replaces Whisper.** Speech still stays at home. The model has a CC BY 4.0 licence, so the README must credit NVIDIA. It runs with `onnx-asr` 0.13.0, a small library on top of `onnxruntime`, which Kokoro already uses.
- **`faster-whisper` stays in the requirements**, because the voice detector (Silero) comes from it. Only the Whisper model goes away.
- **The first piece of the voice becomes shorter.** Today a first sentence is cut at a comma only above 60 characters; it will be cut above 30. The user listens before the merge, because a cut can sound unnatural: it adds a pause of about 0.7 s at the comma.
- **Direct commands accept the endings that Parakeet confuses**, such as "mostre" and "mostro" for "mostra". "Dimmilo ora" asks for the time only when it is the whole sentence: inside a longer one, such as "se lo sai dimmilo ora", it means something else. The transcript itself is never changed.
- **The setting "Language you speak" goes away** (chosen by the user). Parakeet takes no language, so the setting would do nothing.
- **The 800 ms at the end of a question stay.** A shorter wait cuts people who think while they speak.

Dropped, after measuring:

- **The graphics chip of the Mac** (0.3 s with Whisper): the final server has none.
- **Starting speech to text during the silence:** with Parakeet it would save about 0.2 s on the Mac, for a lot of new states to handle. Look at it again if the Ryzen needs more than 0.5 s.

## Expected result

| | Today, Mac | After, Mac | After, Ryzen (guess) |
|---|---|---|---|
| Waiting | 0.9 s | 0.9 s | 0.9 s |
| Speech to text | 2.3 s | 0.2 s | 0.5 s |
| Language model | 0.6 s | 0.6 s | 0.6 s |
| Voice | 0.8 s | 0.6 s | 1.5 s |
| **Total** | **4.5 s** | **2.3 s** | **3.5 s** |

## Flow

```mermaid
flowchart TB
    A["Audio from the board"] --> E["800 ms of silence: the question ends"]
    E --> F["Keep only the parts with speech"]
    F --> P["Parakeet: text"]
    P --> C{"Direct command?"}
    C -->|yes| V["Voice, first piece short"]
    C -->|no| L["Language model"] --> V
```

## Files in `server/`

| File | Change |
|---|---|
| `requirements.txt` | `onnx-asr==0.13.0` |
| `app/download.py` | new: the download with a hash check, moved from `tts.py` |
| `app/tts.py` | uses it; the limit for the first cut goes from 60 to 30 characters |
| `app/stt.py` | downloads the five files of the model from a fixed revision, checks their hashes, loads them and transcribes. The Whisper code, its prompt and the language guess go away. Empty speech still gives an empty text, and the lock stays |
| `app/session.py` | no longer reads the spoken language, nor passes it to `transcribe` |
| `app/intents.py` | one shared pattern for "mostra", used by all the show commands, with the confused endings; "dimmilo ora" as a whole sentence, outside `_TIME` |
| `app/config.py`, `app/api.py`, `web/src/` | the setting "Language you speak" is removed |
| `tests/` | `test_speech.py`, the fake `transcribe` in `test_session.py`, `test_intents.py`, `test_api.py`, `test_base.py`, `settings-form.test.ts` |

## Errors

| Problem | What happens |
|---|---|
| The model cannot be downloaded, or a hash is wrong | The server does not start and the log says why, as today |
| Transcription fails | The usual spoken error, as today |
| Speech in another language | Parakeet knows 25 languages and may write that one. Tha still answers in its own language |

## Tasks

1. **The model, server side**: `download.py`, `stt.py`, `session.py`, the requirements, and the setting removed from `config.py` and `api.py`. Tests: a corrupt download is refused, speech in both languages, silence gives an empty text, a saved `speech_language` is ignored.
2. **`intents.py`**, with tests: the new endings are accepted, "se lo sai dimmilo ora" and other normal sentences do not become commands.
3. **The setting removed from the web page**, with tests. The description of its section changes too.
4. **The first piece of the voice**, with tests, and samples before and after for the user to listen to.
5. **Recordings again** on the final code, in Docker with 4 cores: at least 25 of 30 sentences, 20 of 20 commands with the new endings, median below 0.5 s. Recordings and script stay on the user's computer, outside the repository, and are deleted after the merge.
6. **On the board**: 10 questions, in Italian and English. Write the times here.
7. **Docs**: README (model, licence, download size), `voice-server.md`, the `guidelines` skill, which names faster-whisper, and the roadmap. The README also says how to delete the old Whisper files, up to 2 GB in the models volume, which nothing removes by itself.

Tests, Docker build and a browser check of the Settings page close the work.

**When Tha moves to the Ryzen**, repeat tasks 5 and 6 there. If the voice makes the user wait, or leaves gaps between sentences, a lighter voice is the next step.

## Out of scope

- **Reading the answer while the model writes it.** The whole answer takes 0.6 s, so little is left to gain. Look at it again with a slower model.
- **A new voice**: a separate item in the roadmap.
- **Speech to text on an external service**: voice recordings stay at home.
- **Moving Tha to the Ryzen.**
