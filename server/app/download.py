import hashlib
import os
import urllib.request
from pathlib import Path


def fetch(url: str, dest: Path, sha256: str) -> None:
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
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
