import asyncio
import hashlib
import json
import time

import numpy as np
import pytest

from app import stt, tts
from app.audio import EndOfUtterance, OpusEncoder, resample
from app.download import fetch
from app.session import Session

ITALIAN = "Ciao, mi chiamo Tha. Che tempo fa oggi?"
ENGLISH = "Hi, I'm Tha. It is fourteen degrees and clear outside."


@pytest.fixture(scope="module", autouse=True)
def models():
    stt.load()
    tts.load()


async def test_trim_start_removes_the_silence_before_the_voice():
    pcm = await tts.synthesize(ENGLISH, "en")
    trimmed = tts.trim_start(pcm)

    assert np.flatnonzero(np.abs(trimmed.astype(np.int32)) > 500)[0] <= 1920
    assert len(trimmed) < len(pcm) and np.array_equal(trimmed, pcm[-len(trimmed):])
    silence = np.zeros(2400, np.int16)
    assert len(tts.trim_start(silence)) == len(silence)


async def _speech(sentence: str, language: str) -> np.ndarray:
    """Kokoro output as the board would send it: 16 kHz float32 plus 1.5 s of silence."""
    pcm = await tts.synthesize(sentence, language)
    speech = resample(pcm, 24000, 16000).astype(np.float32) / 32768
    return np.concatenate([speech, np.zeros(int(1.5 * 16000), dtype=np.float32)])


async def test_end_of_utterance_and_transcript_after_kokoro_speech():
    audio = await _speech(ITALIAN, "it")
    speech_len = len(audio) - int(1.5 * 16000)

    eou = EndOfUtterance()
    ended_at = None
    for start in range(0, len(audio), 960):
        if eou.feed(audio[start : start + 960]):
            ended_at = start + 960
            break

    assert ended_at is not None
    assert ended_at >= speech_len  # never ends while still speaking
    assert ended_at <= speech_len + int(1.2 * 16000)

    started = time.perf_counter()
    text = await stt.transcribe(eou.audio)
    print(f"\ntranscribe: {time.perf_counter() - started:.2f}s -> {text!r}")
    assert "che tempo fa" in text.lower()


@pytest.mark.parametrize("language, sentence, words", [
    ("en", ENGLISH, ["tha", "degrees", "outside"]),
    ("it", ITALIAN, ["ciao", "che tempo fa"]),  # the Italian Kokoro voice says "Tha" as "tak"
])
async def test_kokoro_speech_is_detected_and_transcribed(language, sentence, words):
    audio = await _speech(sentence, language)

    text = (await stt.transcribe(audio)).lower()
    for word in words:
        assert word in text, text


@pytest.mark.parametrize("pause", [0.9, 0])
async def test_wake_word_and_question_in_one_burst(test_db, pause):
    """The board sends at once what it kept while it connected: the texts are the ones of real time."""
    class Board:
        def __init__(self):
            self.messages = []

        async def send_text(self, text):
            self.messages.append(json.loads(text))

        async def send_bytes(self, packet):
            pass

        def texts(self):
            return [m["text"] for m in self.messages if m["type"] == "stt"]

    wake, question = [await tts.synthesize(s, "en") for s in ("Hey Davis.", "What time is it?")]
    audio = np.concatenate([wake, np.zeros(int(pause * 24000), np.int16), question, np.zeros(36000, np.int16)])
    silence = OpusEncoder().encode(np.zeros(1440, np.int16))[0]
    board = Board()
    session = Session(board, "dev")
    session.listen()
    for packet in OpusEncoder().encode(audio):
        await session._on_audio(packet)
    started = time.monotonic()
    while not board.texts() and time.monotonic() - started < 20:
        await session._on_audio(silence)  # then live audio, in real time
        await asyncio.sleep(0.06)
    session.pipeline.cancel()
    await asyncio.wait([session.pipeline])
    assert len(board.texts()) == 1 and "what time is it" in board.texts()[0].lower(), board.texts()


async def test_long_speech_is_not_cut():
    speech = (await _speech("What time is it?", "en"))[: -int(1.5 * 16000)]
    audio = np.concatenate([speech] * (int(24 * 16000 / len(speech)) + 1) + [(await _speech("Turn on the lights.", "en"))])[-29 * 16000:]
    assert "lights" in (await stt.transcribe(audio)).lower()


def test_only_latin_letters_can_be_written():
    vocab = {0: "▁Ф", 1: "▁ciao", 2: "è", 3: "<blk>", 4: "Ω", 5: "10", 6: "'"}
    assert stt._other_alphabets(vocab) == [0, 4]

    asr = stt._latin.asr
    scores, _, _ = asr._decode([], asr._create_state(), np.zeros(1024, dtype=np.float32))
    banned = stt._other_alphabets(asr._vocab)
    assert len(banned) > 1000 and np.isneginf(scores[banned]).all()
    assert np.isfinite(np.delete(scores, banned)).all()
    assert np.isfinite(stt._model.asr._decode([], asr._create_state(), np.zeros(1024, dtype=np.float32))[0]).all()


def test_text_in_another_alphabet_is_kept_when_there_is_no_latin_one(monkeypatch):
    class Says:
        def __init__(self, text):
            self.text = text

        def recognize(self, audio, sample_rate):
            return self.text

    monkeypatch.setattr(stt, "speech_only", lambda audio: audio)
    monkeypatch.setattr(stt, "_latin", Says(""))
    monkeypatch.setattr(stt, "_model", Says("Фермай таймер."))
    assert stt._transcribe(np.ones(10, dtype=np.float32)) == "Фермай таймер."


async def test_transcribe_silence_returns_empty_string():
    assert await stt.transcribe(np.zeros(3 * 16000, dtype=np.float32)) == ""


async def test_long_silence_around_and_between_speech_adds_no_words():
    first, second = await _speech("What time is it?", "en"), await _speech("Turn the volume down.", "en")
    silence = np.zeros(6 * 16000, dtype=np.float32)
    text = (await stt.transcribe(np.concatenate([silence, first, silence, second, silence]))).lower()
    assert "what time is it" in text and "turn the volume down" in text and len(text.split()) == 8, text


def test_split_sentences_cuts_only_a_long_first_sentence_at_a_comma():
    long = "The weather in town is clear, with a temperature around 15 degrees, and no rain."
    assert tts.split_sentences(f"{long} {long}") == [
        "The weather in town is clear,", "with a temperature around 15 degrees, and no rain.", long,
    ]
    assert tts.split_sentences("Hi, how are you?") == ["Hi, how are you?"]
    # 43 characters: a long first piece, cut after the comma that follows 25 characters.
    assert tts.split_sentences("Certo, ci penso io adesso, dammi un attimo.") == [
        "Certo, ci penso io adesso,", "dammi un attimo.",
    ]


def test_split_sentences_keeps_decimals_together():
    assert tts.split_sentences("Fa 3.5 gradi. Piove!\nDomani sereno…") == [
        "Fa 3.5 gradi.",
        "Piove!",
        "Domani sereno…",
    ]


def test_corrupt_download_is_rejected(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"truncated model")
    dest = tmp_path / "model.bin"

    with pytest.raises(RuntimeError, match="SHA-256"):
        fetch(source.as_uri(), dest, hashlib.sha256(b"whole model").hexdigest())
    assert not dest.exists()
    assert not (tmp_path / "model.bin.part").exists()

    fetch(source.as_uri(), dest, hashlib.sha256(b"truncated model").hexdigest())
    assert dest.read_bytes() == b"truncated model"
