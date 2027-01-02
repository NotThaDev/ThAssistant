import asyncio
import hashlib
import hmac
import os
import time
from collections import deque
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request

from app import db
from app.config import settings

COOKIE = "tha_session"
HTTPS_COOKIE = "__Host-tha_session"  # the browser accepts __Host- only with Secure, so only over HTTPS
TTL = 30 * 24 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW = 60  # seconds

_failures: dict[str, deque[float]] = {"local": deque(), "network": deque()}  # by source: the network cannot block this computer
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


class ApiError(Exception):
    def __init__(self, status: int, code: str, **extra) -> None:
        self.status = status
        self.code = code
        self.extra = extra


def over_https(request: Request) -> bool:
    # A proxy of the user says it; a client that writes it only changes its own cookie.
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def cookie_name(request: Request) -> str:
    return HTTPS_COOKIE if over_https(request) else COOKIE


def fernet() -> Fernet | None:
    try:
        return Fernet(settings.secret_key.encode())
    except ValueError:  # empty or malformed SECRET_KEY
        return None


def secret_key_ok() -> bool:
    return fernet() is not None


def _digest() -> bytes:
    # Changing the password changes the digest, so every session ends.
    return hmac.new(settings.secret_key.encode(), (settings.admin_password or settings.password_hash).encode(),
                    hashlib.sha256).digest()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()}"


def _matches(password: str) -> bool:
    if settings.admin_password:
        return hmac.compare_digest(password.encode(), settings.admin_password.encode())
    if not settings.password_hash:
        return False
    salt_hex, _, digest_hex = settings.password_hash.partition("$")
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(digest, bytes.fromhex(digest_hex))


def setup_needed() -> bool:
    return not settings.admin_password and not settings.password_hash


async def check_login(password: str, source: str) -> None:
    if setup_needed():
        raise ApiError(409, "setup_needed")
    if fernet() is None:
        raise ApiError(503, "bad_secret_key")
    failures = _failures[source]
    now = time.monotonic()
    while failures and now - failures[0] > FAILURE_WINDOW:
        failures.popleft()
    if len(failures) >= MAX_FAILURES:
        raise ApiError(429, "too_many_attempts")  # also with the right password
    failures.append(now)  # before the slow check: parallel attempts count too
    if not await asyncio.to_thread(_matches, password):
        raise ApiError(401, "wrong_password")
    failures.clear()


async def choose_password(password: str) -> None:
    if fernet() is None:
        raise ApiError(503, "bad_secret_key")
    if not setup_needed():
        raise ApiError(409, "already_set")
    value = await asyncio.to_thread(hash_password, password)
    if not await db.add_password_hash(value):
        raise ApiError(409, "already_set")
    settings.password_hash = value


def _payload(https: bool) -> bytes:
    # The HTTP payload is unchanged, so sessions from before HTTPS stay valid.
    return _digest() + b"https" if https else _digest()


def new_cookie_value(https: bool) -> str:
    return fernet().encrypt(_payload(https)).decode()


def require_session(request: Request) -> None:
    token = request.cookies.get(cookie_name(request))
    key = fernet()
    if not token or key is None or (not settings.admin_password and not settings.password_hash):
        raise ApiError(401, "not_authenticated")
    try:
        payload = key.decrypt(token.encode(), ttl=TTL)  # the cookie is untrusted input
    except (InvalidToken, ValueError):
        raise ApiError(401, "not_authenticated")
    if not hmac.compare_digest(payload, _payload(over_https(request))):
        raise ApiError(401, "not_authenticated")


def origin_ok(headers) -> bool:
    origin = headers.get("origin")
    if not origin or origin == "null":
        return False
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and parts.netloc == headers.get("host")
