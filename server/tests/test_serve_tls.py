import asyncio
import base64
import logging
import secrets
import socket
import ssl
import time
import uuid
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
import websockets
from cryptography.fernet import Fernet

from app import computers, db, live, serve, stt, tls, tts
from app.config import settings

ORIGIN = {"Origin": "https://evil.example"}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def trusting(cert_pem: str) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cadata=cert_pem)
    ctx.check_hostname = False  # the saved certificate is the check, not the address
    return ctx


async def show_board(device: str = "board-1") -> None:
    # Pairing needs a board online and showing its code, as in test_computers.
    await db.save_board(device, "client")
    state = live._live(device)
    state.report = {"ringing": False, "pairing": True}
    state.reported_at = time.monotonic()


@asynccontextmanager
async def running(monkeypatch, tls_pems_ok: bool = True):
    # The fixtures create the database pool in this loop: the server runs as a task in the same loop.
    monkeypatch.setattr(stt, "load", lambda: None)
    monkeypatch.setattr(tts, "load", lambda: None)
    computers._pairing = None
    computers._links.clear()
    live._devices.clear()
    socks = []
    for _ in range(2):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        socks.append(sock)
    main_port = socks[0].getsockname()[1]
    computer_port = free_port()
    monkeypatch.setattr(serve, "COMPUTER_PORT", computer_port)
    if not tls_pems_ok:
        async def no_certificate():
            return None
        monkeypatch.setattr(tls, "server_certificate", no_certificate)
    server = serve.Server(uvicorn.Config("app.serve:app", ws="websockets", log_level="warning"), computer=True)
    task = asyncio.create_task(server.serve(sockets=socks))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
            if tls_pems_ok:
                while server._computer is None or not server._computer.started:
                    await asyncio.sleep(0.01)
        yield server, main_port, computer_port, task
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.shield(task), 10)


async def test_certificate_is_made_once_and_reused(test_db):
    first = await tls.server_certificate()
    assert first == await tls.server_certificate()
    assert tls.der(first[0]).startswith(b"\x30")
    assert "PRIVATE KEY" in first[1]


async def test_new_certificate_when_secret_key_changes(test_db, monkeypatch):
    first = await tls.server_certificate()
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    second = await tls.server_certificate()
    assert second[0] != first[0] and second[1] != first[1]


async def test_no_certificate_without_secret_key(test_db, monkeypatch, caplog):
    monkeypatch.setattr(settings, "secret_key", "")
    with caplog.at_level(logging.WARNING):
        assert await tls.server_certificate() is None
    assert "SECRET_KEY is needed to connect computers" in caplog.text
    assert settings.secret_key == ""


async def test_private_key_is_encrypted_in_settings(test_db):
    _, key_pem = await tls.server_certificate()
    async with db._pool.connection() as conn:
        row = await (await conn.execute("SELECT value FROM settings WHERE key = 'computer_tls_key'")).fetchone()
    assert row is not None and "PRIVATE KEY" not in row[0]
    assert await db.get_setting("computer_tls_key") == key_pem


async def test_port_8002_answers_only_the_computer_routes(test_db, monkeypatch):
    async with running(monkeypatch) as (server, main_port, port, task):
        await show_board()
        pem = (await tls.server_certificate())[0]
        base = f"https://127.0.0.1:{port}"
        async with httpx.AsyncClient(verify=trusting(pem), timeout=5) as c:
            body = {"id": str(uuid.uuid4()), "client_nonce": base64.b64encode(secrets.token_bytes(32)).decode(), "name": "Mac"}
            r = await c.post(f"{base}/computer/pair", json=body)
            assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
            assert "pairing" in r.json()
            for path in ("/api/status", "/health", "/", "/xiaozhi/ota/"):
                assert (await c.get(f"{base}{path}")).status_code == 404
            r = await c.post(f"{base}/computer/pair", json=body, headers=ORIGIN)
            assert r.status_code == 403

        with pytest.raises(httpx.TransportError):  # plain HTTP does not work on the TLS port
            async with httpx.AsyncClient(timeout=5) as c:
                await c.get(f"http://127.0.0.1:{port}/computer/pair")

        other = tls._make()[0]  # another certificate is refused

        def handshake_with_other() -> None:  # blocking: in a thread, the server runs in this loop
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                trusting(other).wrap_socket(raw, server_hostname="tha")

        with pytest.raises(ssl.SSLCertVerificationError):
            await asyncio.to_thread(handshake_with_other)


async def test_paired_computer_connects_over_wss_and_big_message_closes(test_db, monkeypatch):
    async with running(monkeypatch) as (server, _, port, task):
        pem = (await tls.server_certificate())[0]
        computer_id, token = str(uuid.uuid4()), secrets.token_urlsafe(24)
        await db.save_computer(computer_id, "Mac", computers._hash(token))
        headers = {"Device-Id": computer_id, "Authorization": f"Bearer {token}"}
        async with asyncio.timeout(5):
            ws = await websockets.connect(f"wss://127.0.0.1:{port}/computer/v1/", ssl=trusting(pem),
                                          additional_headers=headers)
            assert computers.online(computer_id)
            await ws.send("x" * (16 * 1024 + 1))
            with pytest.raises(websockets.ConnectionClosed):
                await ws.recv()


async def test_stopping_the_main_server_ends_both_with_open_computer_socket(test_db, monkeypatch):
    async with running(monkeypatch) as (server, _, port, task):
        pem = (await tls.server_certificate())[0]
        computer_id, token = str(uuid.uuid4()), secrets.token_urlsafe(24)
        await db.save_computer(computer_id, "Mac", computers._hash(token))
        ws = await websockets.connect(f"wss://127.0.0.1:{port}/computer/v1/", ssl=trusting(pem),
                                      additional_headers={"Device-Id": computer_id, "Authorization": f"Bearer {token}"})
        started = time.monotonic()
        server.should_exit = True
        async with asyncio.timeout(5):
            await task
        assert time.monotonic() - started < 5
        assert server._computer_task.done()
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
        await ws.close()


async def test_main_server_works_when_no_certificate(test_db, monkeypatch):
    async with running(monkeypatch, tls_pems_ok=False) as (server, main_port, port, task):
        assert server._computer is None
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{main_port}", timeout=5) as c:
            assert (await c.get("/health")).status_code == 200
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
