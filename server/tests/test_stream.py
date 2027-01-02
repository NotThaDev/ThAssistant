import asyncio
import json
import signal
import socket
import time

import httpx
import psycopg
import pytest
import pytest_asyncio
import uvicorn
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app import api, auth, board_status, boards, db, live
from app.config import settings
from app.serve import app
from app import serve
from app.serve import Server

BASE = "http://192.168.1.10:8001"
HOST = "http://localhost:8000"
DEVICE = "aa:bb:cc:dd:ee:ff"
PASSWORD = "correct horse"
REPORT = {"volume": 70, "brightness": 100, "battery": 80, "rssi": -55, "firmware": "2.6.1",
          "timer": None, "ringing": False}


@pytest.fixture(autouse=True)
def clean_live(monkeypatch):
    monkeypatch.setattr(live, "HOLD_SECONDS", 0.1)
    live._devices.clear()
    live._pages = 0
    live.closing = False
    yield
    live._devices.clear()
    live._pages = 0
    live.closing = False


@pytest_asyncio.fixture
async def session(test_db, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)


@pytest_asyncio.fixture
async def board(session):
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url=BASE) as c:
        headers = {"Device-Id": DEVICE, "Client-Id": "client-1"}
        code = (await c.post("/xiaozhi/ota/", headers=headers)).json()["activation"]["code"]
        assert await boards.approve(code) == DEVICE


@pytest_asyncio.fixture
async def stream(session, board):
    agen = api.status_stream(request_with_cookie())
    yield agen
    await agen.aclose()


def request_with_cookie() -> Request:
    cookie = f"{auth.COOKIE}={auth.new_cookie_value(False)}"
    return Request({"type": "http", "method": "GET", "path": "/api/status/stream", "scheme": "http",
                    "server": ("localhost", 8000), "access": "local",
                    "headers": [(b"cookie", cookie.encode())]})


async def nxt(agen) -> dict:
    async with asyncio.timeout(5):
        return await agen.__anext__()


async def report_board(**changes) -> None:
    ticket = await live.wait(DEVICE, {**REPORT, **changes})
    live.take(DEVICE, ticket)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def test_stream_without_session_is_refused():
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST) as c:
        assert (await c.get("/api/status/stream")).status_code == 401


async def test_first_event_is_sent_at_once(stream):
    state = await nxt(stream)
    assert state["status"]["db"] == "ok"
    assert [board["id"] for board in state["boards"]] == [DEVICE]
    assert state["boards"][0]["live"] is None
    assert state["boards"][0]["samples"] == []


async def test_new_values_follow_a_report(stream):
    await nxt(stream)
    await report_board(volume=40, temperature=38)
    state = await nxt(stream)
    live_now = state["boards"][0]["live"]
    assert live_now["volume"] == 40
    assert live_now["power"] == round(board_status.power(100), 1)
    assert live_now["power_max"] == round(board_status.MAX_WATTS, 1)
    assert state["boards"][0]["samples"][-1][1:3] == (-55, 38)


async def test_board_gone_offline_gives_live_none(stream, monkeypatch):
    await nxt(stream)
    await report_board()
    assert (await nxt(stream))["boards"][0]["live"] is not None
    monkeypatch.setattr(live, "ONLINE_SECONDS", 0)
    assert (await nxt(stream))["boards"][0]["live"] is None


async def test_expired_session_ends_the_stream(stream, monkeypatch):
    await nxt(stream)
    monkeypatch.setattr(settings, "admin_password", "changed")
    with pytest.raises(StopAsyncIteration):
        await nxt(stream)


async def test_database_down_gives_boards_none_and_the_stream_goes_on(stream, monkeypatch):
    await nxt(stream)
    real_ping = db.ping

    async def down():
        return False

    monkeypatch.setattr(db, "ping", down)
    state = await nxt(stream)
    assert state == {"status": {"db": "error", "key_source": None, "last_answer_at": None}, "boards": None}
    monkeypatch.setattr(db, "ping", real_ping)
    assert (await nxt(stream))["boards"] is not None


async def test_database_error_gives_boards_none_and_the_stream_goes_on(stream, monkeypatch):
    await nxt(stream)
    real_list = db.list_boards

    async def broken():
        raise psycopg.OperationalError("db down")

    monkeypatch.setattr(db, "list_boards", broken)
    assert (await nxt(stream))["boards"] is None
    monkeypatch.setattr(db, "list_boards", real_list)
    assert (await nxt(stream))["boards"] is not None


async def test_closing_the_server_ends_the_stream(stream):
    await nxt(stream)
    live.closing = True
    with pytest.raises(StopAsyncIteration):
        await nxt(stream)


async def test_closing_the_generator_closes_the_page(stream):
    await nxt(stream)
    assert live._pages == 1
    await stream.aclose()
    assert live._pages == 0


async def test_real_server_ends_the_stream_on_disconnect_and_on_stop(board, monkeypatch):
    # The fixtures create the database pool in this loop: the server runs as a task in the same loop.
    # uvicorn re-raises a captured SIGINT when it stops: that would interrupt pytest, so it is skipped here.
    monkeypatch.setattr(signal, "raise_signal", lambda sig: None)
    port = free_port()
    monkeypatch.setattr(serve, "MAIN_PORT", port)
    server = Server(uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", timeout_graceful_shutdown=8))
    task = asyncio.create_task(server.serve())
    cookies = {auth.COOKIE: auth.new_cookie_value(False)}
    try:
        async with asyncio.timeout(5):
            while not server.started:
                await asyncio.sleep(0.01)
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", cookies=cookies, timeout=5) as client:
                async with client.stream("GET", "/api/status/stream") as r:
                    assert r.status_code == 200
                    async for line in r.aiter_lines():
                        if line.startswith("data:"):
                            break
                first = json.loads(line.removeprefix("data:"))
                assert isinstance(first["boards"][0]["created_at"], str)
            while live._pages:
                await asyncio.sleep(0.01)

        async with asyncio.timeout(5):
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", cookies=cookies, timeout=5) as client:
                async with client.stream("GET", "/api/status/stream") as r:
                    async for line in r.aiter_lines():
                        if line.startswith("data:"):
                            break
                    assert live._pages == 1
                    server.handle_exit(signal.SIGINT, None)
                    await asyncio.wait_for(task, 3)
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.shield(task), 5)


async def test_board_that_is_off_keeps_its_last_data_after_a_restart(stream, monkeypatch):
    await nxt(stream)
    await db.save_state(DEVICE, {"report": {**REPORT, "volume": 40}, "samples": [[int(time.time()), -55, 38, 900]]})
    live._devices.clear()
    board = (await nxt(stream))["boards"][0]
    assert board["live"] is None
    assert board["last"]["volume"] == 40
    assert "ssid" not in board["last"] and "ip" not in board["last"]
    assert board["samples"][0][1:3] == (-55, 38)
