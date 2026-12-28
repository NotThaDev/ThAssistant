import asyncio
import os

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import pad_or_trim

from app.audio import RATE_IN, speech_only
from app.config import settings


# Usual commands: Whisper then prefers these words when the sound is unclear.
ITALIAN_PROMPT = (
    "Che ore sono? Che tempo fa domani a Roma? Metti un timer di cinque minuti. Ferma il timer. Mostra il meteo. Vai a dormire."
)


# Whisper always reads 30 s, mostly silence after a short question: 20 s takes about a third less time.
# Measured: at 10 s it starts repeating words.
SHORT_WINDOW = 20


class _Model(WhisperModel):
    """Remembers the last encoder pass, the slowest part: language detection and transcription share it."""

    _last = None
    short = False  # the speech fits in SHORT_WINDOW

    def encode(self, features):
        if self._last is None or not np.array_equal(self._last[0], features):
            window = features[..., : SHORT_WINDOW * self.frames_per_second] if self.short else features
            self._last = (features, super().encode(np.ascontiguousarray(window)))
        return self._last[1]


_model: _Model | None = None
_lock = asyncio.Lock()


def load():
    global _model
    _model = _Model(
        "large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4),
        download_root=settings.models_dir + "/whisper",
    )


def _detect_language(audio: np.ndarray) -> str:
    # Only Italian and English are possible: whatever is more likely wins, the voice language does not matter.
    # Same slice as WhisperModel.generate_segments, so that its encode() call is a repeat of this one.
    features = _model.feature_extractor(audio)
    segment = pad_or_trim(features[:, : min(_model.feature_extractor.nb_max_frames, features.shape[-1] - 1)])
    probs = dict(_model.model.detect_language(_model.encode(segment))[0])
    return max(("it", "en"), key=lambda lang: probs.get(f"<|{lang}|>", 0.0))


def _transcribe(audio: np.ndarray, language: str) -> str:
    # Whisper hallucinates on silence ("Sottotitoli e revisione..."), so it only gets the speech.
    audio = speech_only(audio)
    if not len(audio):
        return ""
    _model.short = len(audio) < (SHORT_WINDOW - 1) * RATE_IN
    if language == "auto":
        language = _detect_language(audio)
    segments, _ = _model.transcribe(
        audio,
        language=language,
        beam_size=5,
        temperature=0,  # by default an unclear sentence is tried up to 6 times, which took up to 28 s
        initial_prompt=ITALIAN_PROMPT if language == "it" else None,
        condition_on_previous_text=False,
    )
    return "".join(s.text for s in segments).strip()


async def transcribe(audio: np.ndarray, language: str = "auto") -> str:
    await _lock.acquire()
    # Cancelling the caller does not stop the thread: release the lock only when it ends.
    work = asyncio.ensure_future(asyncio.to_thread(_transcribe, audio, language))
    work.add_done_callback(lambda _: _lock.release())
    return await asyncio.shield(work)
