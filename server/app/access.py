"""Who can open the web page: this computer, the home network over HTTP, or over HTTPS with a domain on Cloudflare."""

import asyncio
import contextlib
import logging
import os
import re
import shutil
import socket
import ssl
import time
from datetime import datetime
from pathlib import Path

import httpx
import uvicorn
from cryptography import x509

from app import db
from app.auth import ApiError, setup_needed
from app.config import settings

log = logging.getLogger(__name__)

HTTPS_PORT = 8443  # inside the container; compose publishes it as 443
CLOUDFLARE = "https://api.cloudflare.com/client/v4"
DOMAIN_RE = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
TOKEN_RE = re.compile(r"[\x21-\x7e]{1,200}")
MIN_PASSWORD = 8
LEGO_TIMEOUT = 300  # seconds
RENEW_EVERY = 12 * 3600
RETRY_AFTER = 3600  # Let's Encrypt limits the failures: also across restarts

# idle | working | failed (a renewal) | setup_failed (a new domain: what worked before still works)
state = {"state": "idle", "error": None}

_server: uvicorn.Server | None = None
_serving: asyncio.Task | None = None
_renewing: asyncio.Task | None = None
_tasks: set[asyncio.Task] = set()  # a task nobody holds can be collected before it ends


def password_ok() -> bool:
    # A chosen password is always long enough; one from .env may not be.
    return not settings.admin_password or len(settings.admin_password) >= MIN_PASSWORD


def allowed(kind: str) -> bool:
    """Whether the page answers there now. Anything not known is closed."""
    if kind == "local":
        return True
    if setup_needed() or not password_ok():
        return False
    if kind == "network":
        return settings.access_mode == "local" and settings.network is True
    return kind == "https" and settings.access_mode == "cloudflare"


def https_url(path: str = "") -> str:
    port = "" if settings.https_port == 443 else f":{settings.https_port}"
    return f"https://{settings.access_domain}{port}{path}"


def _files(domain: str) -> tuple[Path, Path]:
    folder = settings.certs_dir / "certificates"
    return folder / f"{domain}.crt", folder / f"{domain}.key"


def expires() -> datetime | None:
    if settings.access_mode != "cloudflare":
        return None
    try:
        return x509.load_pem_x509_certificate(_files(settings.access_domain)[0].read_bytes()).not_valid_after_utc
    except (OSError, ValueError):
        return None


async def body(kind: str) -> dict:
    until = expires()
    return {
        "mode": settings.access_mode, "network": settings.network, "domain": settings.access_domain,
        "has_token": await db.get_setting("cloudflare_token") is not None,
        "state": state["state"], "error": state["error"], "expires": until.isoformat() if until else None,
        "url": https_url() if settings.access_mode == "cloudflare" else None,
        "network_port": settings.network_port, "password_ok": password_ok(), "here": kind,
    }


async def set_local(network: bool) -> None:
    if state["state"] == "working":
        raise ApiError(409, "busy")
    if network and not password_ok():
        raise ApiError(409, "short_password")
    await db.save_settings({"access_mode": "local", "network": "1" if network else "0",
                            "access_domain": None, "cloudflare_token": None})
    settings.access_mode, settings.network, settings.access_domain = "local", network, ""
    state.update(state="idle", error=None)
    _background(_leave_https())  # not awaited: this request may have come over HTTPS


async def set_cloudflare(domain: str, token: str) -> None:
    domain = domain.strip().lower().rstrip(".")
    if not DOMAIN_RE.fullmatch(domain):
        raise ApiError(422, "bad_domain")
    if not password_ok():
        raise ApiError(409, "short_password")
    if state["state"] == "working":
        raise ApiError(409, "busy")
    previous = dict(state)
    state.update(state="working", error=None)  # before the first await: of two requests only one goes on
    try:
        token = token.strip()
        if not token and domain == settings.access_domain:
            token = await db.get_setting("cloudflare_token") or ""
        if not TOKEN_RE.fullmatch(token):
            raise ApiError(422, "token_rejected")
        await _check_cloudflare(domain, token)
    except BaseException:
        state.update(previous)
        raise
    _background(_turn_on(domain, token))


async def _check_cloudflare(domain: str, token: str) -> None:
    """The token works and sees the domain. Its right to change the DNS is known only when lego uses it."""
    labels = domain.split(".")
    try:
        async with httpx.AsyncClient(timeout=10, headers={"Authorization": f"Bearer {token}"}) as http:
            for i in range(len(labels) - 1):
                r = await http.get(f"{CLOUDFLARE}/zones", params={"name": ".".join(labels[i:])})
                if r.status_code in (400, 401, 403):
                    raise ApiError(422, "token_rejected")
                if r.status_code != 200:
                    raise ApiError(502, "cloudflare_unreachable")
                if r.json().get("result"):
                    return
    except (httpx.HTTPError, ValueError, AttributeError):
        raise ApiError(502, "cloudflare_unreachable")
    raise ApiError(422, "domain_not_found")


async def _turn_on(domain: str, token: str) -> None:
    old = settings.access_domain
    try:
        error = await _lego(domain, token)
        if error is None:
            await _serve(domain)
            await db.save_settings({"access_mode": "cloudflare", "access_domain": domain, "cloudflare_token": token})
            settings.access_mode, settings.access_domain = "cloudflare", domain
            (settings.certs_dir / "last_failure").unlink(missing_ok=True)
            if old and old != domain:
                for file in (settings.certs_dir / "certificates").glob(f"{old}.*"):
                    file.unlink(missing_ok=True)
    except Exception:
        log.exception("HTTPS could not be turned on")
        error = "certificate_failed"
        if settings.access_mode == "cloudflare":  # a new domain failed after its certificate: back to the old one
            with contextlib.suppress(Exception):
                await _serve(settings.access_domain)
        else:
            await _stop()
    state.update(state="setup_failed" if error else "idle", error=error)


async def _lego(domain: str, token: str) -> str | None:
    """Gets the certificate, or renews it if it is due. Returns the error code, or None."""
    process = None
    try:
        # Only what lego needs: never the environment of the server, which has the other secrets.
        process = await asyncio.create_subprocess_exec(
            "lego", "--log.format", "text", "run", "--accept-tos", "--path", str(settings.certs_dir),
            "--dns", "cloudflare", "--dns.resolvers", "1.1.1.1", "--no-random-sleep", "-d", domain,
            env={"PATH": os.environ.get("PATH", ""), "HOME": str(settings.certs_dir), "CF_DNS_API_TOKEN": token},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(process.communicate(), LEGO_TIMEOUT)
    except TimeoutError:
        out = b"no answer in time"
    except OSError as e:
        out = f"lego did not start: {type(e).__name__}".encode()
    finally:
        if process is not None and process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process is not None and process.returncode == 0:
        return None
    text = out.decode(errors="replace").replace(token, "***").strip()
    log.error("certificate for %s failed: %s", domain, text[-600:])
    return "rate_limited" if "rateLimited" in text else "certificate_failed"


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        yield  # the first server handles the signals and stops this one: see serve.py


async def _serve(domain: str) -> None:
    """Starts HTTPS, or gives the new certificate to the server that runs already."""
    global _server, _serving
    certificate, key = _files(domain)
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(certificate, key)  # a bad pair stops here
    if _server is not None and _serving is not None and not _serving.done() and not _server.should_exit:
        _server.config.ssl.load_cert_chain(certificate, key)  # used from the next connection
        return
    if _serving is not None:
        await asyncio.wait([_serving])
    from app import serve  # it imports this module

    # Bound here: uvicorn ends the whole process when it cannot bind.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", HTTPS_PORT))
        config = uvicorn.Config(serve.app, lifespan="off", ws="websockets", timeout_graceful_shutdown=8,
                                log_config=None, ssl_certfile=certificate, ssl_keyfile=key)
        _server = _Server(config)
        _serving = asyncio.create_task(_server.serve(sockets=[sock]))
        while not _server.started:
            if _serving.done():
                raise RuntimeError("HTTPS did not start")
            await asyncio.sleep(0.05)
    except BaseException:
        sock.close()
        raise


def stop_soon() -> None:
    """From the signal handler: both servers stop together, within the time Docker gives."""
    if _server is not None:
        _server.should_exit = True


async def _stop() -> None:
    stop_soon()
    if _serving is not None:
        await asyncio.wait([_serving])


async def _leave_https() -> None:
    await _stop()
    if settings.access_mode == "local" and state["state"] != "working":
        # The content only: the folder is a volume.
        for item in settings.certs_dir.glob("*"):
            shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)


async def _renew_forever() -> None:
    while True:
        try:
            if settings.access_mode == "cloudflare" and state["state"] != "working":
                await _renew()
        except Exception:
            log.exception("certificate renewal failed")
        await asyncio.sleep(RENEW_EVERY)


async def _renew() -> None:
    domain = settings.access_domain
    failed = settings.certs_dir / "last_failure"
    with contextlib.suppress(OSError):
        if time.time() - failed.stat().st_mtime < RETRY_AFTER:
            state.update(state="failed", error="certificate_failed")
            return
    token = await db.get_setting("cloudflare_token")
    if not token:  # SECRET_KEY changed
        state.update(state="failed", error="token_unreadable")
        return
    state.update(state="working", error=None)
    error: str | None = "certificate_failed"
    try:
        error = await _lego(domain, token)
        if error is None:
            await _serve(domain)
        with contextlib.suppress(OSError):
            failed.touch() if error else failed.unlink(missing_ok=True)
    finally:
        state.update(state="failed" if error else "idle", error=error)


async def start() -> None:
    """At the start of the server: HTTPS with the saved certificate at once, then the renewal."""
    global _renewing
    if settings.access_mode == "cloudflare":
        try:
            await _serve(settings.access_domain)
        except Exception as e:  # localhost must work anyway
            log.warning("no HTTPS with the saved certificate: %s", type(e).__name__)
    _renewing = asyncio.create_task(_renew_forever())


async def close() -> None:
    for task in [_renewing, *_tasks]:
        if task is not None:
            task.cancel()
    await _stop()


def _background(coroutine) -> None:
    task = asyncio.create_task(coroutine)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
