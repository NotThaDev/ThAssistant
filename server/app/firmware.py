"""Where a firmware comes from: built here (local) or released on GitHub (github), both in the same layout."""
import asyncio
import hashlib
import json
import logging
import re
import shutil
import tempfile
import time
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.config import settings

log = logging.getLogger(__name__)

FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"  # local/ has the one built here
VERSION_PATTERN = r"\d+\.\d+\.\d+(-local\.\d+)?"
VERSION_RE = re.compile(VERSION_PATTERN)
GITHUB_RE = re.compile(r"\d+\.\d+\.\d+")
TAG_RE = re.compile(r"firmware-v(\d+\.\d+\.\d+)")
PART_NAMES = ("bootloader", "partitions", "otadata", "app", "assets")  # all of them are flashed over USB
BUILDER_URL = "http://builder:8080"
CACHE_TTL = 600  # seconds: GitHub limits the anonymous requests, so every answer is kept this long
MANIFEST_MAX = 64 * 1024  # bytes
FILE_MAX = 16 * 1024 * 1024
OFF = {"state": "off", "percent": 0, "version": None, "error": None}


@dataclass(frozen=True)
class Part:
    path: Path
    sha256: str
    size: int
    address: int


@dataclass(frozen=True)
class Bundle:
    source: str
    version: str
    parts: dict[str, Part]

    @property
    def app(self) -> Part:
        return self.parts["app"]

    @property
    def assets(self) -> Part:
        return self.parts["assets"]


def _root(source: str) -> Path | None:
    if source == "local":
        return FIRMWARE_DIR / "local"
    if source == "github":
        return Path(settings.models_dir) / "firmware"
    return None


def _valid(source: str, version: str) -> bool:
    return VERSION_RE.fullmatch(version) is not None and (source == "local" or GITHUB_RE.fullmatch(version) is not None)


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def find(source: str, version: str) -> Bundle | None:
    root = _root(source)
    if root is None or not _valid(source, version):  # checked before the version becomes a path
        return None
    folder = root / version
    try:
        manifest = json.loads((folder / "firmware.json").read_text())
        if manifest["version"] != version:
            return None
        parts = {name: Part(folder / f"{name}.bin", manifest[name]["sha256"], manifest[name]["size"], manifest[name]["address"])
                 for name in PART_NAMES}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for part in parts.values():
        if not part.path.is_file():
            return None
        if part.path.stat().st_size != part.size:
            log.warning("firmware file %s does not match the manifest", part.path.name)
            return None
    return Bundle(source, version, parts)


def local_version() -> str | None:
    try:
        version = (FIRMWARE_DIR / "local" / "latest").read_text().strip()
    except OSError:
        return None
    return version if find("local", version) else None


def _newest_downloaded() -> str | None:
    root = _root("github")
    names = [folder.name for folder in root.iterdir()] if root.is_dir() else []
    ready = [name for name in names if GITHUB_RE.fullmatch(name) and find("github", name)]
    return max(ready, key=_key, default=None)


_latest: tuple[float, tuple[str, str | None]] | None = None  # (expires, answer)
_latest_lock = asyncio.Lock()


async def github_latest() -> tuple[str, str | None]:
    global _latest
    async with _latest_lock:  # two pages wait for one request
        if _latest is None or _latest[0] <= time.monotonic():
            _latest = (time.monotonic() + CACHE_TTL, await _fetch_latest())
        return _latest[1]


async def _fetch_latest() -> tuple[str, str | None]:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get("https://api.github.com/repos/NotThaDev/ThAssistant/releases?per_page=30",
                                        headers={"Accept": "application/vnd.github+json"})
        response.raise_for_status()
        found = [match[1] for release in response.json()
                 if (match := TAG_RE.fullmatch(release["tag_name"])) and not release["draft"] and not release["prerelease"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.warning("firmware releases on GitHub unavailable: %s", e)
        return "unreachable", await asyncio.to_thread(_newest_downloaded)
    return ("ok", max(found, key=_key)) if found else ("none", None)


_download_lock = asyncio.Lock()


async def download(version: str, in_use: Collection[str] = ()) -> Bundle | None:
    """The GitHub bundle of `version`, downloaded if missing. None when it cannot be had."""
    if not _valid("github", version):
        return None
    async with _download_lock:
        if (bundle := find("github", version)) is not None:
            return bundle
        root = _root("github")
        root.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=root, prefix=".download-"))
        try:
            await _fetch_bundle(version, tmp)
            shutil.rmtree(root / version, ignore_errors=True)  # a broken folder of that name
            await asyncio.to_thread(tmp.rename, root / version)
        except Exception as e:  # any failure leaves nothing behind
            log.warning("firmware %s from GitHub failed: %s", version, e)
            return None
        finally:
            await asyncio.to_thread(shutil.rmtree, tmp, ignore_errors=True)
        await asyncio.to_thread(_prune, root, version, in_use)
        return find("github", version)


async def _fetch_bundle(version: str, folder: Path) -> None:
    base = f"https://github.com/NotThaDev/ThAssistant/releases/download/firmware-v{version}"
    async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
        manifest = await _get(client, f"{base}/firmware.json", MANIFEST_MAX)
        data = json.loads(manifest)
        if data["version"] != version:
            raise ValueError("the manifest has another version")
        await asyncio.to_thread((folder / "firmware.json").write_bytes, manifest)
        for name in PART_NAMES:
            content = await _get(client, f"{base}/{name}.bin", FILE_MAX)
            await asyncio.to_thread(_store, folder / f"{name}.bin", content, data[name]["sha256"], data[name]["size"])


async def _get(client: httpx.AsyncClient, url: str, limit: int) -> bytes:
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content += chunk
            if len(content) > limit:
                raise ValueError(f"{url} is larger than {limit} bytes")
    return bytes(content)


def _store(path: Path, content: bytes, sha256: str, size: int) -> None:
    if len(content) != size or hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError(f"{path.name} does not match the manifest")
    path.write_bytes(content)


def _prune(root: Path, keep: str, in_use: Collection[str]) -> None:
    for folder in root.iterdir():
        if GITHUB_RE.fullmatch(folder.name) and _key(folder.name) < _key(keep) and folder.name not in in_use:
            shutil.rmtree(folder, ignore_errors=True)


async def builder_state() -> dict:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            data = (await client.get(f"{BUILDER_URL}/")).json()
        if data["state"] not in ("idle", "building", "done", "failed"):
            raise ValueError(f"unknown state {data['state']}")
        return {"state": data["state"], "percent": int(data["percent"]),
                "version": data.get("version"), "error": data.get("error")}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return dict(OFF)


async def start_build() -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            return (await client.post(f"{BUILDER_URL}/build")).json()
    except (httpx.HTTPError, ValueError):
        return None
