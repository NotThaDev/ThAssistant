import asyncio
import hashlib
import logging
import socket
from types import SimpleNamespace

import httpx
import psycopg
import pytest
import pytest_asyncio
import uvicorn
import websockets
from httpx import ASGITransport, AsyncClient

from app import boards, db, main, serve, stt, tts
from app.config import settings

BASE = "http://192.168.1.10:8001"
DEVICE = "aa:bb:cc:dd:ee:ff"
CLIENT = "client-1"


def ids(device=DEVICE, client=CLIENT) -> dict:
    return {"Device-Id": device, "Client-Id": client}


def reset() -> None:
    boards._pending.clear()
    boards._sockets.clear()


class FakeSession:
    """Accepts the socket and keeps it open until the client closes it."""

    def __init__(self, ws, device_id):
        self.ws = ws

    async def run(self):
        while (await self.ws.receive())["type"] != "websocket.disconnect":
            pass


@pytest_asyncio.fixture
async def client(test_db, monkeypatch):
    reset()
    monkeypatch.setattr(boards, "Session", FakeSession)
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url=BASE) as c:
        yield c
    reset()


async def pair(c: AsyncClient, device=DEVICE, client=CLIENT) -> str:
    code = (await c.post("/xiaozhi/ota/", headers=ids(device, client))).json()["activation"]["code"]
    assert await boards.approve(code) == device
    return (await c.post("/xiaozhi/ota/", headers=ids(device, client))).json()["websocket"]["token"]


@pytest_asyncio.fixture
async def device_url(test_db, monkeypatch):
    reset()
    monkeypatch.setattr(boards, "Session", FakeSession)
    server = uvicorn.Server(uvicorn.Config(boards.device_app, port=0, lifespan="off", ws="websockets", log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield f"ws://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/xiaozhi/v1/"
    server.should_exit = True
    await task
    reset()


def ws_headers(device: str, token: str | None) -> dict:
    headers = {"Device-Id": device}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


@pytest.mark.parametrize("language", ["en", "it"])
async def test_first_request_gives_code_and_challenge(client, language):
    await db.set_setting("language", language)
    r = await client.post("/xiaozhi/ota/", headers=ids())
    assert r.status_code == 200
    body = r.json()
    activation = body["activation"]
    assert activation["code"].isdigit() and len(activation["code"]) == 6
    assert activation["code"] in activation["message"]
    assert activation["challenge"] and activation["timeout_ms"] == 30000
    assert body["websocket"]["url"] == "ws://192.168.1.10:8001/xiaozhi/v1/"
    assert "mqtt" not in body and "firmware" not in body and "token" not in body["websocket"]
    assert "websocket" in body and "server_time" in body


@pytest.mark.parametrize(
    "proto, url",
    [
        ("https", "wss://tha.example.com/xiaozhi/v1/"),
        ("http", "ws://tha.example.com/xiaozhi/v1/"),
        ("nonsense", "ws://tha.example.com/xiaozhi/v1/"),
    ],
)
async def test_websocket_scheme_follows_forwarded_proto(client, proto, url):
    headers = {**ids(), "Host": "tha.example.com", "X-Forwarded-Proto": proto}
    r = await client.post("/xiaozhi/ota/", headers=headers)
    assert r.json()["websocket"]["url"] == url


async def test_server_time_has_epoch_ms_and_rome_offset(client):
    server_time = (await client.post("/xiaozhi/ota/", headers=ids())).json()["server_time"]
    assert isinstance(server_time["timestamp"], int) and server_time["timestamp"] > 1_700_000_000_000
    assert server_time["timezone_offset"] in (60, 120)


async def test_same_code_on_repeat(client):
    first = (await client.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
    second = (await client.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
    assert first == second


async def test_activate_202_then_approve_then_200(client):
    code = (await client.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
    r = await client.post("/xiaozhi/ota/activate", headers=ids())
    assert r.status_code == 202 and r.json() == {}
    assert await boards.approve(code) == DEVICE
    r = await client.post("/xiaozhi/ota/activate", headers=ids())
    assert r.status_code == 200 and r.json() == {}


async def test_token_is_given_once_and_stored_hashed(client):
    token = await pair(client)
    board = await db.get_board(DEVICE)
    assert board["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    again = (await client.post("/xiaozhi/ota/", headers=ids())).json()
    assert "token" not in again["websocket"] and "activation" not in again


async def test_two_simultaneous_requests_get_one_token(client):
    other = "11:22:33:44:55:66"
    code = (await client.post("/xiaozhi/ota/", headers=ids(other))).json()["activation"]["code"]
    await boards.approve(code)
    first, second = await asyncio.gather(
        client.post("/xiaozhi/ota/", headers=ids(other)),
        client.post("/xiaozhi/ota/", headers=ids(other)),
    )
    tokens = [r.json()["websocket"].get("token") for r in (first, second)]
    assert sum(t is not None for t in tokens) == 1


async def test_expired_and_unknown_codes(client, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(boards, "time", SimpleNamespace(monotonic=lambda: clock[0], time=lambda: 1.7e9))
    code = (await client.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
    clock[0] += boards.CODE_TTL + 1
    assert await boards.approve(code) is None
    assert await boards.approve("000000") is None


async def test_21st_waiting_code_is_503(client):
    for n in range(boards.MAX_PENDING):
        r = await client.post("/xiaozhi/ota/", headers=ids(f"dev-{n}"))
        assert r.status_code == 200
    r = await client.post("/xiaozhi/ota/", headers=ids("dev-extra"))
    assert r.status_code == 503
    # Same board again still gets its existing code.
    assert (await client.post("/xiaozhi/ota/", headers=ids("dev-0"))).status_code == 200


async def test_other_client_id_never_gets_token_and_old_pairing_holds(client):
    old_token = await pair(client)
    r = await client.post("/xiaozhi/ota/", headers=ids(client="client-2"))
    assert "activation" in r.json() and "token" not in r.json()["websocket"]
    assert await boards.verify(DEVICE, f"Bearer {old_token}")
    code_new = r.json()["activation"]["code"]
    # Still the old token until the new code is approved.
    r = await client.post("/xiaozhi/ota/", headers=ids(client="client-2"))
    assert r.json()["activation"]["code"] == code_new
    await boards.approve(code_new)
    assert not await boards.verify(DEVICE, f"Bearer {old_token}")
    new_token = (await client.post("/xiaozhi/ota/", headers=ids(client="client-2"))).json()["websocket"]["token"]
    assert await boards.verify(DEVICE, f"Bearer {new_token}")


async def test_status_401_and_llm_values(client, monkeypatch):
    token = await pair(client)
    assert (await client.get("/xiaozhi/status", headers=ids())).status_code == 401
    r = await client.get("/xiaozhi/status", headers={**ids(), "Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json() == {"llm": "ok"}
    monkeypatch.setattr(settings, "llm_api_key", None)
    r = await client.get("/xiaozhi/status", headers={**ids(), "Authorization": f"Bearer {token}"})
    assert r.json() == {"llm": "missing_key"}


async def test_verify_never_raises_on_odd_input(client):
    await pair(client)
    for odd in [None, "", "Bearer", "Basic abc", "Bearer é", "Bearer a b", "bearer x"]:
        assert await boards.verify(DEVICE, odd) is False
    assert await boards.verify("no-such-device", "Bearer x") is False


async def test_http_token_status_on_wrong_device_refused(client):
    token = await pair(client)
    other = ids("11:22:33:44:55:66")
    r = await client.get("/xiaozhi/status", headers={**other, "Authorization": f"Bearer {token}"})
    assert r.status_code == 401


async def test_ws_refused_without_or_with_wrong_token(device_url):
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url=BASE) as c:
        token = await pair(c)
        other = await pair(c, device="11:22:33:44:55:66")
    with pytest.raises(websockets.InvalidStatus) as e:
        await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, None))
    assert e.value.response.status_code == 403
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, "wrong"))
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, other))
    ws = await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, token))
    await ws.close()


async def test_ws_refused_after_remove_and_open_ws_closed(device_url):
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url=BASE) as c:
        token = await pair(c)
    ws = await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, token))
    assert await boards.remove(DEVICE) is True
    with pytest.raises(websockets.ConnectionClosed) as e:
        await asyncio.wait_for(ws.recv(), 2)
    assert e.value.rcvd.code == 1008
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(device_url, additional_headers=ws_headers(DEVICE, token))


async def test_origin_refused(client, device_url):
    r = await client.post("/xiaozhi/ota/", headers={**ids(), "Origin": "http://evil.example"})
    assert r.status_code == 403
    r = await client.get("/xiaozhi/status", headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    with pytest.raises(websockets.InvalidStatus) as e:
        await websockets.connect(device_url, origin="http://evil.example")
    assert e.value.response.status_code == 403


async def test_bad_host_is_400(client):
    r = await client.post("/xiaozhi/ota/", headers={**ids(), "Host": "bad host!"})
    assert r.status_code == 400


async def test_big_body_413_with_and_without_content_length(client):
    r = await client.post("/xiaozhi/ota/", headers=ids(), content=b"x" * (16 * 1024 + 1))
    assert r.status_code == 413

    async def chunks():
        for _ in range(17):
            yield b"x" * 1024

    r = await client.post("/xiaozhi/ota/", headers=ids(), content=chunks())
    assert r.status_code == 413
    r = await client.post("/xiaozhi/ota/", headers=ids(), content=b"x" * (16 * 1024))
    assert r.status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Client-Id": CLIENT},
        {"Device-Id": DEVICE},
        {"Device-Id": DEVICE, "Client-Id": "c" * 65},
        {"Device-Id": "é".encode(), "Client-Id": CLIENT},
    ],
)
async def test_bad_ids_are_400(client, headers):
    r = await client.post("/xiaozhi/ota/", headers=headers)
    assert r.status_code == 400


async def test_64_char_ids_are_accepted(client):
    r = await client.post("/xiaozhi/ota/", headers=ids("d" * 64, "c" * 64))
    assert r.status_code == 200


async def test_database_error_is_503(client, monkeypatch):
    async def broken(device_id):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(db, "get_board", broken)
    r = await client.post("/xiaozhi/ota/", headers=ids())
    assert r.status_code == 503


async def test_no_secrets_in_logs(client, caplog):
    caplog.set_level(logging.DEBUG)
    code = (await client.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
    await boards.approve(code)
    token = await pair(client, device="99:99:99:99:99:99", client="c9")
    await client.get("/xiaozhi/status", headers={**ids("99:99:99:99:99:99", "c9"), "Authorization": f"Bearer {token}"})
    assert code not in caplog.text and token not in caplog.text


@pytest_asyncio.fixture
async def both(test_db, monkeypatch):
    reset()
    monkeypatch.setattr(stt, "load", lambda: None)
    monkeypatch.setattr(tts, "load", lambda: None)
    monkeypatch.setattr(boards, "Session", FakeSession)
    monkeypatch.setattr(main, "Session", FakeSession)
    socks = []
    for _ in range(2):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        socks.append(sock)
    main_port, dev_port = socks[0].getsockname()[1], socks[1].getsockname()[1]
    monkeypatch.setattr(serve, "DEVICE_PORT", dev_port)
    server = uvicorn.Server(uvicorn.Config("app.serve:app", ws="websockets", log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=socks))
    while not server.started:
        await asyncio.sleep(0.01)
    yield main_port, dev_port
    server.should_exit = True
    await task
    reset()


async def test_two_ports_through_real_server(both):
    main_port, dev_port = both
    dev_base = f"http://127.0.0.1:{dev_port}"
    async with httpx.AsyncClient(base_url=dev_base) as d:
        for path in ("/", "/health", "/api/status"):
            assert (await d.get(path)).status_code == 404
        code = (await d.post("/xiaozhi/ota/", headers=ids())).json()["activation"]["code"]
        await boards.approve(code)
        token = (await d.post("/xiaozhi/ota/", headers=ids())).json()["websocket"]["token"]
        assert (await d.get("/xiaozhi/status", headers={**ids(), "Authorization": f"Bearer {token}"})).status_code == 200
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{main_port}") as m:
        assert (await m.get("/health")).status_code == 200
        r = await m.post("/xiaozhi/ota/", headers=ids())
        assert r.status_code >= 400 and "websocket" not in r.text

    with pytest.raises(websockets.InvalidStatus) as e:
        await websockets.connect(f"{dev_base.replace('http', 'ws')}/xiaozhi/v1/", additional_headers=ws_headers(DEVICE, None))
    assert e.value.response.status_code == 403
    ws = await websockets.connect(f"{dev_base.replace('http', 'ws')}/xiaozhi/v1/", additional_headers=ws_headers(DEVICE, token))
    await ws.close()
    ws = await websockets.connect(f"ws://127.0.0.1:{main_port}/xiaozhi/v1/", additional_headers=ws_headers(DEVICE, None))
    await ws.close()
