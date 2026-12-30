"""Computers: paired with a code shown on a board, then sent commands over a WebSocket."""
import asyncio
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass

import psycopg
from fastapi import FastAPI, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app import db, live
from app.config import get_language

PAIR_SECONDS = 120
MAX_ATTEMPTS = 5
ANSWER_SECONDS = 5  # a command not answered by then fails as "timeout"

ACTIONS = frozenset({
    "open_app", "close_app", "volume_set", "volume_up", "volume_down", "mute", "unmute",
    "media_play", "media_pause", "media_next", "media_previous", "lock", "suspend", "restart", "shut_down",
})
RISKY = frozenset({"close_app", "suspend", "restart", "shut_down"})
KNOWN_ERRORS = frozenset({"app_not_found", "app_not_open", "nothing_playing", "no_permission", "unknown_action", "failed"})
OFFLINE = {"ok": False, "error": "offline"}
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
NAME_CHARS = re.compile(r"[^\w '.\-]")

TEXTS = {
    "en": {"title": "Pair a computer", "hint": "Type this code on the computer", "done": "Connected"},
    "it": {"title": "Abbina un computer", "hint": "Scrivi questo codice sul computer", "done": "Collegato"},
}

computer_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

certificate: bytes = b""  # the server certificate in DER form, set from outside at start


class Refused(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


@dataclass
class _Pairing:
    id: str  # random: only who started the pairing can use it
    computer_id: str
    code: str
    client_nonce: bytes
    server_nonce: bytes
    boards: list[str]
    expires: float
    attempts: int = 0


_pairing: _Pairing | None = None
_links: dict[str, "_Link"] = {}


def proof(code: str, side: bytes, client_nonce: bytes, server_nonce: bytes, cert: bytes) -> bytes:
    key = hashlib.scrypt(code.encode(), salt=client_nonce + server_nonce, n=2**15, r=8, p=1,
                         maxmem=64 * 2**20, dklen=32)
    return hmac.new(key, side + client_nonce + server_nonce + cert, hashlib.sha256).digest()


async def _prove(pairing: _Pairing, side: bytes) -> bytes:
    # scrypt is slow on purpose: off the event loop
    return await asyncio.to_thread(proof, pairing.code, side, pairing.client_nonce, pairing.server_nonce, certificate)


def clean_name(name: str) -> str:
    return NAME_CHARS.sub("", name).strip()[:32].strip() or "Computer"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _live_pairing() -> _Pairing | None:
    global _pairing
    if _pairing is not None and _pairing.expires <= time.monotonic():
        _pairing = None
    return _pairing


def _check_free(computer_id: str) -> None:
    current = _live_pairing()
    if current is not None and current.computer_id != computer_id:
        raise Refused(409, "busy")


def _end(pairing: _Pairing) -> None:
    global _pairing
    if _pairing is pairing:
        _pairing = None
    for board in pairing.boards:
        live.queue(board, {"dashboard": {"name": "none"}})


async def _shown_boards() -> list[str]:
    online = [b["id"] for b in await db.list_boards() if live.online(b["id"])]
    if not online:
        raise Refused(409, "no_board")
    shown = [b for b in online if (live.snapshot(b) or {}).get("pairing") is True]
    if not shown:
        raise Refused(409, "old_firmware")
    return shown


def _check32(value: str) -> str:
    if len(base64.b64decode(value, validate=True)) != 32:
        raise ValueError("not 32 bytes")
    return value


class PairIn(BaseModel):
    id: str = Field(max_length=36)
    client_nonce: str = Field(max_length=64)

    @field_validator("id")
    @classmethod
    def _uuid(cls, value: str) -> str:
        return str(uuid.UUID(value))

    @field_validator("client_nonce")
    @classmethod
    def _nonce(cls, value: str) -> str:
        return _check32(value)


class ConfirmIn(BaseModel):
    pairing: str = Field(max_length=64)
    name: str
    proof: str = Field(max_length=64)

    @field_validator("proof")
    @classmethod
    def _proof(cls, value: str) -> str:
        return _check32(value)


@computer_app.post("/computer/pair")
async def start_pairing(body: PairIn) -> dict:
    global _pairing
    _check_free(body.id)
    boards = await _shown_boards()
    language = await get_language()
    _check_free(body.id)  # another start may have come in while waiting
    old = _live_pairing()
    if old is not None:
        _end(old)  # the same computer starts again: the old code stops
    code = f"{secrets.randbelow(10**8):08d}"
    pairing = _Pairing(
        id=secrets.token_urlsafe(16), computer_id=body.id, code=code,
        client_nonce=base64.b64decode(body.client_nonce), server_nonce=secrets.token_bytes(32),
        boards=boards, expires=time.monotonic() + PAIR_SECONDS,
    )
    _pairing = pairing
    data = {
        "title": TEXTS[language]["title"], "code": f"{code[:4]} {code[4:]}", "hint": TEXTS[language]["hint"],
        "seconds": PAIR_SECONDS,
    }
    for board in boards:
        live.queue(board, {"dashboard": {"name": "codice", "data": json.dumps(data, ensure_ascii=False)}})
    return {"pairing": pairing.id, "server_nonce": base64.b64encode(pairing.server_nonce).decode()}


@computer_app.post("/computer/pair/confirm")
async def confirm_pairing(body: ConfirmIn) -> dict:
    global _pairing
    pairing = _live_pairing()
    if pairing is None or not hmac.compare_digest(pairing.id.encode(), body.pairing.encode()):
        raise Refused(404, "expired")
    if pairing.attempts >= MAX_ATTEMPTS:  # the last ones are still being checked
        raise Refused(403, "wrong_code")
    pairing.attempts += 1  # counted before the slow check, so parallel requests cannot guess freely
    expected = await _prove(pairing, b"client")
    if _live_pairing() is not pairing:  # ended or replaced while checking
        raise Refused(404, "expired")
    if not hmac.compare_digest(expected, base64.b64decode(body.proof)):
        if pairing.attempts >= MAX_ATTEMPTS:
            _end(pairing)
        raise Refused(403, "wrong_code")
    _pairing = None  # used up: a second request with the same proof gets "expired"
    token = secrets.token_urlsafe(32)
    name = await db.save_computer(pairing.computer_id, clean_name(body.name), _hash(token))
    await _disconnect(pairing.computer_id)  # the old token stops working
    language = await get_language()
    done = {"title": name, "hint": TEXTS[language]["done"], "done": True, "seconds": 3}
    for board in pairing.boards:
        live.queue(board, {"dashboard": {"name": "codice", "data": json.dumps(done, ensure_ascii=False)}})
    server = await _prove(pairing, b"server")
    return {"proof": base64.b64encode(server).decode(), "token": token, "name": name}


class _Link:
    """One connected computer: one command at a time, each answered by its id."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.lock = asyncio.Lock()
        self.last_id = 0
        self.waiting: dict[int, asyncio.Future] = {}
        self.closed = False

    async def send(self, action: str, args: dict) -> dict:
        async with self.lock:
            if self.closed:
                return dict(OFFLINE)
            self.last_id += 1
            message_id = self.last_id
            future = asyncio.get_running_loop().create_future()
            self.waiting[message_id] = future
            try:
                await self.ws.send_json({"id": message_id, "action": action, **args})
                return await asyncio.wait_for(future, ANSWER_SECONDS)
            except TimeoutError:
                return {"ok": False, "error": "timeout"}
            except Exception:  # the socket went away while sending
                return dict(OFFLINE)
            finally:
                self.waiting.pop(message_id, None)

    def fail(self) -> None:
        self.closed = True
        for future in self.waiting.values():
            if not future.done():
                future.set_result(dict(OFFLINE))


def _answer(data: dict) -> dict:
    if data.get("ok") is True:
        return {"ok": True}
    error = data.get("error")
    result = {"ok": False, "error": error if isinstance(error, str) and error in KNOWN_ERRORS else "failed"}
    similar = data.get("similar")
    if isinstance(similar, list):
        result["similar"] = [CONTROL.sub("", s)[:64] for s in similar if isinstance(s, str)][:5]
    return result


async def _close_ws(link: _Link) -> None:
    link.fail()
    try:
        await asyncio.wait_for(link.ws.close(code=1008), 2)
    except Exception:  # already gone
        pass


async def _disconnect(computer_id: str) -> None:
    link = _links.pop(computer_id, None)
    if link is not None:
        await _close_ws(link)


async def _authorized(computer_id: str, authorization: str | None) -> bool:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme != "Bearer" or not token:
        return False
    computer = await db.get_computer(computer_id)
    return computer is not None and hmac.compare_digest(_hash(token), computer["token_hash"])


def online(computer_id: str) -> bool:
    return computer_id in _links


async def run(computer_id: str, action: str, **args) -> dict:
    if action not in ACTIONS:
        return {"ok": False, "error": "unknown_action"}
    link = _links.get(computer_id)
    if link is None:
        return dict(OFFLINE)
    return await link.send(action, args)


async def remove(computer_id: str) -> bool:
    removed = await db.delete_computer(computer_id)
    await _disconnect(computer_id)
    return removed


@computer_app.websocket("/computer/v1/")
async def link_route(ws: WebSocket) -> None:
    computer_id = ws.headers.get("device-id", "")
    if not await _authorized(computer_id, ws.headers.get("authorization")):
        await ws.close()  # before accept: the program sees 403
        return
    await ws.accept()
    link = _Link(ws)
    old = _links.get(computer_id)
    _links[computer_id] = link  # the newest connection wins
    try:
        if old is not None:
            await _close_ws(old)
        # Again, now that the link is registered: the computer may have been removed meanwhile.
        if not await _authorized(computer_id, ws.headers.get("authorization")):
            await ws.close(code=1008)
            return
        await db.touch_computer(computer_id)
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            try:
                data = json.loads(message.get("text") or "")
            except (TypeError, ValueError):
                continue
            if not isinstance(data, dict) or type(data.get("id")) is not int:
                continue
            future = link.waiting.get(data["id"])
            if future is not None and not future.done():
                future.set_result(_answer(data))
    finally:
        link.fail()  # its waiting commands fail at once
        if _links.get(computer_id) is link:  # a newer link must stay registered
            del _links[computer_id]


@computer_app.exception_handler(Refused)
async def refused(request, exc: Refused) -> JSONResponse:
    return JSONResponse({"error": exc.code}, status_code=exc.status)


@computer_app.exception_handler(RequestValidationError)
async def invalid_input(request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"error": "invalid_input"}, status_code=422)  # no pydantic detail: it echoes the values


@computer_app.exception_handler(psycopg.Error)
async def db_error(request, exc: psycopg.Error) -> JSONResponse:
    return JSONResponse({"error": "db_unavailable"}, status_code=503)


def tool(names: list[str]) -> dict:
    """The OpenAI function the model sees, with the names of the paired computers."""
    return {
        "type": "function",
        "function": {
            "name": "control_computer",
            "description": (
                "Controls the user's computer: apps, its volume, what is playing (music, videos, also in the browser), "
                "lock, suspend, restart, shut down. Use it only when the user talks about a computer, an app or what is playing; "
                "volume, brightness and sleep without a computer are about Tha itself. "
                "The server itself asks the user to confirm risky actions, so call the tool at once and do not ask."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": sorted(ACTIONS), "description": "What to do."},
                    "app": {"type": "string", "description": "Name of the app, only for open_app and close_app."},
                    "level": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Volume, only for volume_set."},
                    "computer": {"type": "string", "enum": names, "description": "Computer to use; leave out for the default one."},
                },
                "required": ["action"],
            },
        },
    }
