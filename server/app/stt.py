import asyncio
import copy
import os
import unicodedata
from collections.abc import Callable
from pathlib import Path

import numpy as np
import onnx_asr
import onnxruntime

from app.audio import RATE_IN, speech_only
from app.config import settings
from app.download import fetch

# Parakeet TDT 0.6B v3 by NVIDIA (CC BY 4.0), converted to ONNX. A fixed revision, so that the hashes always match.
BASE_URL = (
    "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/14bad591109f9512ad41f964d38c55b3c5d4a67e/"
)
FILES = {
    "config.json": "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c",
    "vocab.txt": "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
    "nemo128.onnx": "52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07",
    "decoder_joint-model.int8.onnx": "4a4a463225c6fb65618ce2d26b4a38e825a372a170b7dcbc1cd23a3e6d6dc5b0",
    "encoder-model.int8.onnx": "9aae7296cc0207f48dab8f983a8a359ec21cf7bdc224d0e70af1a817681cc441",
}

_model = None  # may write any alphabet
_latin = None  # the same model, Latin letters only
_lock = asyncio.Lock()


def _other_alphabets(vocab: dict[int, str]) -> list[int]:
    return [i for i, token in vocab.items()
            if any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN") for c in token)]


def _only_latin(model):
    """Parakeet can take a short Italian sentence for Russian ("Фермай таймер"), and the commands do not match."""
    latin = copy.copy(model)
    latin.asr = copy.copy(model.asr)
    banned = _other_alphabets(model.asr._vocab)

    def decode(*args):
        scores, step, state = model.asr._decode(*args)
        scores[banned] = -np.inf
        return scores, step, state

    latin.asr._decode = decode  # not a public hook: check it when onnx-asr is updated
    return latin


def load():
    global _model, _latin
    model_dir = Path(settings.models_dir) / "parakeet"
    for name, sha256 in FILES.items():
        fetch(BASE_URL + name, model_dir / name, sha256)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 4)  # four are enough: 0.2 s for a short question
    _model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", model_dir, quantization="int8", sess_options=options)
    _latin = _only_latin(_model)


def _read(audio: np.ndarray) -> str:
    audio = speech_only(audio)
    # The language is recognized by the model, which cannot be told which one to expect.
    if not len(audio):
        return ""
    # Sometimes nothing is left in Latin letters: the language model understands the other text too.
    return _latin.recognize(audio, sample_rate=RATE_IN).strip() or _model.recognize(audio, sample_rate=RATE_IN).strip()


def _louder(audio: np.ndarray) -> np.ndarray:
    peak = float(np.abs(audio).max(initial=0))
    return audio * min(0.3 / peak, 60) if peak else audio


def _transcribe(audio: np.ndarray, accept: Callable[[str], bool] | None = None) -> str:
    text = _read(audio)
    if not text or accept is None or accept(text):
        return text
    # Louder always would lose some sentences that are fine now: only for a second try.
    again = _read(_louder(audio))
    return again if again and accept(again) else text


async def transcribe(audio: np.ndarray, accept: Callable[[str], bool] | None = None) -> str:
    """When `accept` refuses the text, the audio is read again. The result can still be a text that it refuses."""
    await _lock.acquire()
    # Cancelling the caller does not stop the thread: release the lock only when it ends.
    work = asyncio.ensure_future(asyncio.to_thread(_transcribe, audio, accept))
    work.add_done_callback(lambda _: _lock.release())
    return await asyncio.shield(work)
