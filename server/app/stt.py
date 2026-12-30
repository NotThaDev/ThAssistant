import asyncio
import os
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

_model = None
_lock = asyncio.Lock()


def load():
    global _model
    model_dir = Path(settings.models_dir) / "parakeet"
    for name, sha256 in FILES.items():
        fetch(BASE_URL + name, model_dir / name, sha256)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 4)  # four are enough: 0.2 s for a short question
    _model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", model_dir, quantization="int8", sess_options=options)


def _transcribe(audio: np.ndarray) -> str:
    audio = speech_only(audio)
    # The language is recognized by the model, which cannot be told which one to expect.
    return _model.recognize(audio, sample_rate=RATE_IN).strip() if len(audio) else ""


async def transcribe(audio: np.ndarray) -> str:
    await _lock.acquire()
    # Cancelling the caller does not stop the thread: release the lock only when it ends.
    work = asyncio.ensure_future(asyncio.to_thread(_transcribe, audio))
    work.add_done_callback(lambda _: _lock.release())
    return await asyncio.shield(work)
