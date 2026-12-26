import asyncio

import numpy as np
from faster_whisper import WhisperModel

from app.audio import has_speech
from app.config import settings

_model: WhisperModel | None = None
_lock = asyncio.Lock()


def load():
    global _model
    _model = WhisperModel("small", device="cpu", compute_type="int8", download_root=settings.models_dir + "/whisper")


def _detect_language(audio: np.ndarray) -> str:
    # Only Italian and English are possible: whatever is more likely wins, the voice language does not matter.
    _, _, probs = _model.detect_language(audio)
    probs = dict(probs)
    return max(("it", "en"), key=lambda lang: probs.get(lang, 0.0))


def _transcribe(audio: np.ndarray) -> str:
    # Whisper hallucinates on silence ("Sottotitoli e revisione..."), so VAD gates it first.
    if not has_speech(audio):
        return ""
    segments, _ = _model.transcribe(
        audio,
        language=_detect_language(audio),
        beam_size=1,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    return "".join(s.text for s in segments).strip()


async def transcribe(audio: np.ndarray) -> str:
    await _lock.acquire()
    # Cancelling the caller does not stop the thread: release the lock only when it ends.
    work = asyncio.ensure_future(asyncio.to_thread(_transcribe, audio))
    work.add_done_callback(lambda _: _lock.release())
    return await asyncio.shield(work)
