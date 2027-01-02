import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictBool, StrictInt, field_validator
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import auth, db, live, updates
from app.config import get_language, get_llm_config
from app.session import Session
from app.texts import TEXTS

log = logging.getLogger(__name__)

CODE_TTL = 600  # seconds
MAX_PENDING = 20
MAX_BODY = 16 * 1024
HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,253}(:\d{1,5})?")
ID_RE = re.compile(r"[ -~]{1,64}")  # printable ASCII

device_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

_pending: dict[tuple[str, str], tuple[str, float]] = {}  # (device_id, client_id) -> (code, expires)
_sockets: dict[str, set[WebSocket]] = {}


def _prune() -> None:
    now = time.monotonic()
    for key in [k for k, (_, expires) in _pending.items() if expires <= now]:
        del _pending[key]


def _new_code() -> str:
    used = {code for code, _ in _pending.values()}
    while True:
        code = f"{secrets.randbelow(10**6):06d}"
        if code not in used:
            return code


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _close(device_id: str) -> None:
    live.drop(device_id)
    updates.drop(device_id)
    for ws in _sockets.pop(device_id, set()):
        try:
            await asyncio.wait_for(ws.close(code=1008), 2)
        except Exception:  # already gone, or a sleeping board that never answers the close
            pass


async def approve(code: str) -> str | None:
    _prune()
    key = next((k for k, (c, _) in _pending.items() if c == code), None)
    if key is None:
        return None
    device_id, client_id = key
    await db.save_board(device_id, client_id)
    _pending.pop(key, None)
    await _close(device_id)  # the old token stops working
    return device_id


async def remove(device_id: str) -> bool:
    removed = await db.delete_board(device_id)
    await _close(device_id)
    return removed


async def verify(device_id: str, authorization: str | None) -> bool:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme != "Bearer" or not token:
        return False
    board = await db.get_board(device_id)
    if not board or not board["token_hash"]:
        return False
    return hmac.compare_digest(_hash(token), board["token_hash"])


def _ids(headers: Headers) -> tuple[str, str]:
    device_id = headers.get("device-id", "")
    client_id = headers.get("client-id", "")
    if not (ID_RE.fullmatch(device_id) and ID_RE.fullmatch(client_id)):
        raise HTTPException(400, "bad_ids")
    return device_id, client_id


def _pairing(device_id: str, client_id: str, language: str) -> dict:
    _prune()
    key = (device_id, client_id)
    if key not in _pending:
        if len(_pending) >= MAX_PENDING:
            raise HTTPException(503, "too_many_pending")
        _pending[key] = (_new_code(), time.monotonic() + CODE_TTL)
    code = _pending[key][0]
    return {
        "code": code,
        "message": TEXTS[language]["pairing"].format(code=code),
        "challenge": secrets.token_urlsafe(16),
        "timeout_ms": 30000,
    }


@device_app.post("/xiaozhi/ota/")
async def ota(request: Request) -> dict:
    device_id, client_id = _ids(request.headers)
    now = datetime.now(ZoneInfo("Europe/Rome"))
    result = {
        "server_time": {
            "timestamp": int(time.time() * 1000),
            "timezone_offset": int(now.utcoffset().total_seconds() // 60),
        },
        "websocket": {"url": f"{'wss' if auth.over_https(request) else 'ws'}://{request.headers['host']}/xiaozhi/v1/"},
    }
    board = await db.get_board(device_id)
    if board and board["client_id"] == client_id:
        if board["token_hash"] is None:
            token = secrets.token_urlsafe(32)
            if await db.claim_board_token(device_id, client_id, _hash(token)):
                result["websocket"]["token"] = token
    else:
        result["activation"] = _pairing(device_id, client_id, await get_language())
    return result


@device_app.post("/xiaozhi/ota/activate")
async def activate(request: Request) -> JSONResponse:
    device_id, client_id = _ids(request.headers)
    board = await db.get_board(device_id)
    approved = board is not None and board["client_id"] == client_id
    return JSONResponse({}, status_code=200 if approved else 202)


@device_app.get("/xiaozhi/status")
async def status(request: Request) -> dict:
    device_id = request.headers.get("device-id", "")
    if not await verify(device_id, request.headers.get("authorization")):
        raise HTTPException(401, "unauthorized")
    await db.touch_board(device_id)
    return {"llm": "ok" if (await get_llm_config()).api_key else "missing_key"}


class StatusIn(BaseModel):
    volume: StrictInt = Field(ge=0, le=100)
    brightness: StrictInt = Field(ge=0, le=100)
    battery: StrictInt | None = Field(default=None, ge=0, le=100)
    rssi: StrictInt | None = Field(default=None, ge=-127, le=0)
    firmware: str = Field(max_length=32)
    timer: StrictInt | None = Field(default=None, ge=0, le=86400)
    ringing: StrictBool
    charging: StrictBool | None = None
    usb: StrictBool | None = None
    uptime: StrictInt | None = Field(default=None, ge=0)
    reset_reason: str | None = Field(default=None, max_length=32)
    heap_free: StrictInt | None = Field(default=None, ge=0)
    heap_min: StrictInt | None = Field(default=None, ge=0)
    heap_total: StrictInt | None = Field(default=None, ge=0)
    temperature: StrictInt | None = Field(default=None, ge=-50, le=150)
    ssid: str | None = Field(default=None, max_length=32)
    ip: str | None = Field(default=None, max_length=45)
    assets: str | None = Field(default=None, max_length=64)  # None: firmware that cannot update over Wi-Fi

    @field_validator("charging", "usb", "uptime", "reset_reason", "heap_free", "heap_min", "heap_total",
                     "temperature", "ssid", "ip", "assets", mode="wrap")
    @classmethod
    def _optional(cls, value, handler):
        # A refused report makes the board show the disconnected face, so extra data must never cause it.
        try:
            return handler(value)
        except ValueError:  # pydantic's ValidationError is one
            return None


async def restore(device_id: str) -> None:
    if live.needs_restore(device_id):
        live.restore(device_id, await db.get_state(device_id))


@device_app.post("/xiaozhi/status")
async def status_report(request: Request, response: Response, body: StatusIn) -> dict:
    device_id = request.headers.get("device-id", "")
    if not await verify(device_id, request.headers.get("authorization")):
        raise HTTPException(401, "unauthorized")
    await db.touch_board(device_id)
    await restore(device_id)
    if state := live.state_to_save(device_id):  # up to the previous report, which is intended
        await db.save_state(device_id, state)
    if auth.over_https(request):  # the board reuses its connection, and the handshake, only if the answer says so
        response.headers["Connection"] = "keep-alive"
    report = body.model_dump()
    await updates.on_report(device_id, report)  # before the wait: a command it queues leaves with this answer
    ticket = await live.wait(device_id, report)
    try:
        configured = (await get_llm_config()).api_key
    except BaseException:  # the commands stay queued for the next request
        live.release(device_id, ticket)
        raise
    return {"llm": "ok" if configured else "missing_key", "commands": live.take(device_id, ticket)}


@device_app.get("/xiaozhi/firmware/{ticket}")
async def firmware(ticket: str) -> StreamingResponse:
    # No board token: the ticket came in the authenticated status answer, and it works once.
    found = updates.take(ticket)
    if found is None:
        raise HTTPException(404, "not_found")
    update, part = found
    return StreamingResponse(updates.stream(update, part), media_type="application/octet-stream",
                             headers={"Content-Length": str(part.size)})


@device_app.websocket("/xiaozhi/v1/")
async def xiaozhi(ws: WebSocket) -> None:
    device_id = ws.headers.get("device-id", "")
    if not await verify(device_id, ws.headers.get("authorization")):
        await ws.close()  # before accept: the board sees 403
        return
    await ws.accept()
    _sockets.setdefault(device_id, set()).add(ws)
    session = Session(ws, device_id)
    live.register(device_id, session)
    try:
        # Again, now that _close() can find this socket: the board may have been removed meanwhile.
        if not await verify(device_id, ws.headers.get("authorization")):
            await ws.close(code=1008)
            return
        await db.touch_board(device_id)
        await session.run()
    finally:
        live.unregister(device_id, session)
        sockets = _sockets.get(device_id)
        if sockets is not None:
            sockets.discard(ws)
            if not sockets:
                del _sockets[device_id]


@device_app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"error": "invalid_input"}, status_code=422)  # no pydantic detail: it echoes the values


@device_app.exception_handler(psycopg.Error)
async def db_error(request: Request, exc: psycopg.Error) -> JSONResponse:
    log.warning("database error: %s", type(exc).__name__)
    return JSONResponse({"error": "db_unavailable"}, status_code=503)


async def _refuse(scope: Scope, receive: Receive, send: Send, status: int, code: str) -> None:
    if scope["type"] == "websocket":
        await receive()  # the handshake request, then close before accept
        await send({"type": "websocket.close"})
    else:
        await JSONResponse({"error": code}, status_code=status)(scope, receive, send)


class DeviceGuard:
    """Refuses browsers (Origin), bad Host and bodies over 16 KB before any route runs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if "origin" in headers:
            return await _refuse(scope, receive, send, 403, "bad_origin")
        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)
        if not HOST_RE.fullmatch(headers.get("host", "")):
            return await _refuse(scope, receive, send, 400, "bad_host")
        length = headers.get("content-length", "0")
        if length.isdigit() and int(length) > MAX_BODY:
            return await _refuse(scope, receive, send, 413, "too_large")
        # Read the body here, counting bytes: chunked requests have no Content-Length.
        body = b""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            if len(body) > MAX_BODY:
                return await _refuse(scope, receive, send, 413, "too_large")
            if not message.get("more_body", False):
                break
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


device_app.add_middleware(DeviceGuard)
