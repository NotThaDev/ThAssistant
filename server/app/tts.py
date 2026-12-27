import asyncio
import hashlib
import os
import re
import urllib.request
from pathlib import Path

import numpy as np
from kokoro_onnx import Kokoro

from app.config import settings

BASE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
FILES = {
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
VOICES = {"en": ("am_michael", "en-us"), "it": ("im_nicola", "it")}  # language -> (voice, phonemizer lang)

_kokoro: Kokoro | None = None
_lock = asyncio.Lock()
_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n")
_CLAUSE = re.compile(r"(.{20,}?[,;:])\s+(.+)", re.DOTALL)
_MARKUP = re.compile(r"[*_#`]")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\U0001F1E6-\U0001F1FF\u200d\ufe0f]")


def _download(url: str, dest: Path, sha256: str) -> None:
    # Written under a temporary name and renamed only once the hash matches: a broken download is never loaded.
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as src, part.open("wb") as out:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != sha256:
        part.unlink()
        raise RuntimeError(f"{dest.name}: SHA-256 mismatch")
    os.replace(part, dest)


def load():
    global _kokoro
    model_dir = Path(settings.models_dir) / "kokoro"
    for name, sha256 in FILES.items():
        if not (model_dir / name).exists():
            model_dir.mkdir(parents=True, exist_ok=True)
            _download(BASE_URL + name, model_dir / name, sha256)
    _kokoro = Kokoro(str(model_dir / "kokoro-v1.0.onnx"), str(model_dir / "voices-v1.0.bin"))


def split_sentences(text: str) -> list[str]:
    sentences = [s.strip() for s in _SPLIT.split(text) if s.strip()]
    # The first piece decides how long the user waits: cut a long one at the first comma after a few words.
    if sentences and len(sentences[0]) > 60 and (cut := _CLAUSE.match(sentences[0])):
        sentences[:1] = [cut[1], cut[2]]
    return sentences


def clean(text: str) -> str:
    return " ".join(_EMOJI.sub("", _MARKUP.sub("", text)).split())


def trim_start(pcm: np.ndarray) -> np.ndarray:
    """Cut the 0.2-0.4 s of silence Kokoro puts before the voice, or the board moves its mouth too early."""
    voice = np.flatnonzero(np.abs(pcm.astype(np.int32)) > 500)
    # 80 ms stay before the first loud sample: soft consonants are below the threshold.
    return pcm[max(0, voice[0] - 1920):] if voice.size else pcm


def _synthesize(sentence: str, language: str) -> np.ndarray:
    voice, lang = VOICES[language]
    samples, _ = _kokoro.create(sentence, voice=voice, lang=lang, trim=False)  # Kokoro is 24 kHz, like the board
    return np.clip(samples * 32767, -32768, 32767).astype(np.int16)


async def synthesize(sentence: str, language: str) -> np.ndarray:
    await _lock.acquire()
    # Cancelling the caller does not stop the thread: release the lock only when it ends.
    work = asyncio.ensure_future(asyncio.to_thread(_synthesize, sentence, language))
    work.add_done_callback(lambda _: _lock.release())
    return await asyncio.shield(work)
