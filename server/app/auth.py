import hashlib
import hmac
import time
from collections import deque
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request

from app.config import settings

COOKIE = "tha_session"
TTL = 30 * 24 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW = 60  # seconds

_failures: deque[float] = deque()  # one user, so the limit is global


class ApiError(Exception):
    def __init__(self, status: int, code: str, **extra) -> None:
        self.status = status
        self.code = code
        self.extra = extra


def fernet() -> Fernet | None:
    try:
        return Fernet(settings.secret_key.encode())
    except ValueError:  # empty or malformed SECRET_KEY
        return None


def secret_key_ok() -> bool:
    return fernet() is not None


def _digest() -> bytes:
    # Changing the password changes the digest, so every session ends.
    return hmac.new(settings.secret_key.encode(), settings.admin_password.encode(), hashlib.sha256).digest()


def check_login(password: str) -> None:
    if not settings.admin_password:
        raise ApiError(503, "login_disabled")
    if fernet() is None:
        raise ApiError(503, "bad_secret_key")
    now = time.monotonic()
    while _failures and now - _failures[0] > FAILURE_WINDOW:
        _failures.popleft()
    if len(_failures) >= MAX_FAILURES:
        raise ApiError(429, "too_many_attempts")  # also with the right password
    if not hmac.compare_digest(password.encode(), settings.admin_password.encode()):
        _failures.append(now)
        raise ApiError(401, "wrong_password")
    _failures.clear()


def new_cookie_value() -> str:
    return fernet().encrypt(_digest()).decode()


def require_session(request: Request) -> None:
    token = request.cookies.get(COOKIE)
    key = fernet()
    if not token or key is None or not settings.admin_password:
        raise ApiError(401, "not_authenticated")
    try:
        payload = key.decrypt(token.encode(), ttl=TTL)  # the cookie is untrusted input
    except (InvalidToken, ValueError):
        raise ApiError(401, "not_authenticated")
    if not hmac.compare_digest(payload, _digest()):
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
