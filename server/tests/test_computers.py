import asyncio
import base64
import hashlib
import json
import secrets
import time

import pytest
import pytest_asyncio
import uvicorn
import websockets
from httpx import ASGITransport, AsyncClient

from app import computers, db, live

BASE = "http://computer.test"
BOARD = "aa:bb:cc:dd:ee:01"
BOARD2 = "aa:bb:cc:dd:ee:02"
COMPUTER = "6f1c2a3e-1111-4b2c-8d9e-000000000001"
COMPUTER2 = "6f1c2a3e-1111-4b2c-8d9e-000000000002"
CERT = b"test certificate"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def reset() -> None:
    computers._pairing = None
    computers._links.clear()
    live._devices.clear()


async def board(device: str = BOARD, pairing: bool = True) -> None:
    await db.save_board(device, "client")  # a paired board, as the boards module saves it
    state = live._live(device)
    state.report = {"ringing": False, "pairing": pairing}
    state.reported_at = time.monotonic()


def queued(device: str = BOARD, name: str = "dashboard") -> dict:
    return live._devices[device].commands[name][0]


def code_of(device: str = BOARD) -> str:
    return json.loads(queued(device)["data"])["code"].replace(" ", "")


@pytest_asyncio.fixture
async def client(test_db, monkeypatch):
    reset()
    monkeypatch.setattr(computers, "certificate", CERT)
    async with AsyncClient(transport=ASGITransport(app=computers.computer_app), base_url=BASE) as c:
        yield c
    reset()


@pytest_asyncio.fixture
async def link_url(test_db, monkeypatch):
    reset()
    monkeypatch.setattr(computers, "certificate", CERT)
    server = uvicorn.Server(uvicorn.Config(computers.computer_app, port=0, lifespan="off", ws="websockets", log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield f"ws://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/computer/v1/"
    server.should_exit = True
    await task
    reset()


async def start(c: AsyncClient, computer: str = COMPUTER, nonce: bytes | None = None):
    nonce = nonce or secrets.token_bytes(32)
    r = await c.post("/computer/pair", json={"id": computer, "client_nonce": b64(nonce)})
    return r, nonce


async def confirm(c: AsyncClient, pairing: str, nonce: bytes, server_nonce: bytes, code: str, name: str = "MacBook"):
    value = b64(computers.proof(code, b"client", nonce, server_nonce, CERT))
    return await c.post("/computer/pair/confirm", json={"pairing": pairing, "name": name, "proof": value})


async def pair_computer(c: AsyncClient, computer: str = COMPUTER, name: str = "MacBook") -> dict:
    r, nonce = await start(c, computer)
    body = r.json()
    r2 = await confirm(c, body["pairing"], nonce, base64.b64decode(body["server_nonce"]), code_of(), name)
    assert r2.status_code == 200, r2.text
    return r2.json()


async def wait_online(computer: str = COMPUTER) -> None:
    for _ in range(200):
        if computers.online(computer):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("not online")


async def connect_ws(url: str, token: str, computer: str = COMPUTER):
    return await websockets.connect(url, additional_headers={"Device-Id": computer, "Authorization": f"Bearer {token}"})


async def reply(ws, answer: dict) -> dict:
    message = json.loads(await asyncio.wait_for(ws.recv(), 2))
    await ws.send(json.dumps({"id": message["id"], **answer}))
    return message


# --- proof and names ---

def test_proof_matches_fixed_example():
    c, s = bytes(range(32)), bytes(range(32, 64))
    assert b64(computers.proof("48217390", b"client", c, s, CERT)) == "QjGG1u+4zimTQz8LubDss3d93T7g3UOux4uHfptYAvA="
    assert b64(computers.proof("48217390", b"server", c, s, CERT)) == "ze2F8gSemnZ8kDK9XTwgePiKdD/Fwk/B3L4SSyXtwUg="


@pytest.mark.parametrize("raw,clean", [
    ("  Davide's  MacBook!! ", "Davide's  MacBook"),
    ("Salotto-_.", "Salotto-_."),
    ("!!!", "Computer"),
    ("", "Computer"),
    ("x" * 40, "x" * 32),
    ("Città 2", "Città 2"),
    ("tab\there\x00", "tabhere"),
])
def test_clean_name(raw, clean):
    assert computers.clean_name(raw) == clean


# --- pairing over HTTP ---

async def test_right_code_pairs_and_saves_hash(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    assert set(body) == {"pairing", "server_nonce"}
    code = code_of()
    assert code not in r.text  # the code goes to the board only
    server_nonce = base64.b64decode(body["server_nonce"])
    r2 = await confirm(client, body["pairing"], nonce, server_nonce, code)
    assert r2.status_code == 200
    out = r2.json()
    assert out["name"] == "MacBook"
    server_proof = computers.proof(code, b"server", nonce, server_nonce, CERT)
    assert base64.b64decode(out["proof"]) == server_proof
    computer = await db.get_computer(COMPUTER)
    assert computer["token_hash"] == hashlib.sha256(out["token"].encode()).hexdigest()
    done = json.loads(queued()["data"])
    assert done["done"] is True and done["title"] == "MacBook"


async def test_wrong_code_then_right_code(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    server_nonce = base64.b64decode(body["server_nonce"])
    wrong = await confirm(client, body["pairing"], nonce, server_nonce, "00000000")
    assert wrong.status_code == 403 and wrong.json() == {"error": "wrong_code"}
    right = await confirm(client, body["pairing"], nonce, server_nonce, code_of())
    assert right.status_code == 200


async def test_expired_pairing_is_refused(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    computers._pairing.expires = time.monotonic() - 1
    r2 = await confirm(client, body["pairing"], nonce, base64.b64decode(body["server_nonce"]), code_of())
    assert r2.status_code == 404 and r2.json() == {"error": "expired"}


async def test_five_wrong_attempts_end_pairing_and_clear_board(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    server_nonce = base64.b64decode(body["server_nonce"])
    code = code_of()
    for _ in range(4):
        assert (await confirm(client, body["pairing"], nonce, server_nonce, "11111111")).status_code == 403
    fifth = await confirm(client, body["pairing"], nonce, server_nonce, "11111111")
    assert fifth.status_code == 403
    assert queued() == {"name": "none"}
    right = await confirm(client, body["pairing"], nonce, server_nonce, code)
    assert right.status_code == 404 and right.json() == {"error": "expired"}


async def test_other_pairing_id_is_refused_and_counts_nothing(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    r2 = await confirm(client, "not-the-pairing", nonce, base64.b64decode(body["server_nonce"]), code_of())
    assert r2.status_code == 404
    assert computers._pairing.attempts == 0  # a wrong id counts nothing


async def test_second_computer_is_busy(client):
    await board()
    await start(client, COMPUTER)
    r, _ = await start(client, COMPUTER2)
    assert r.status_code == 409 and r.json() == {"error": "busy"}


async def test_same_computer_starts_again_and_old_code_stops(client):
    await board()
    first, _ = await start(client, COMPUTER)
    second, _ = await start(client, COMPUTER)
    assert second.status_code == 200
    assert second.json()["pairing"] != first.json()["pairing"]


async def test_no_board_and_old_firmware(client):
    r, _ = await start(client)
    assert r.status_code == 409 and r.json() == {"error": "no_board"}
    await board(pairing=False)
    r, _ = await start(client)
    assert r.status_code == 409 and r.json() == {"error": "old_firmware"}


async def test_proof_used_twice_is_refused(client):
    await board()
    r, nonce = await start(client)
    body = r.json()
    server_nonce = base64.b64decode(body["server_nonce"])
    code = code_of()
    assert (await confirm(client, body["pairing"], nonce, server_nonce, code)).status_code == 200
    again = await confirm(client, body["pairing"], nonce, server_nonce, code)
    assert again.status_code == 404


async def test_repairing_keeps_name_and_default_and_disables_old_token(client):
    await board()
    first = await pair_computer(client, COMPUTER, "MacBook")
    second = await pair_computer(client, COMPUTER, "Other")
    computer = await db.get_computer(COMPUTER)
    assert computer["name"] == "MacBook" and second["name"] == "MacBook"
    assert [c["is_default"] for c in await db.list_computers()] == [True]
    assert computer["token_hash"] != hashlib.sha256(first["token"].encode()).hexdigest()


async def test_names_are_unique_ignoring_case(client):
    await board()
    await pair_computer(client, COMPUTER, "MacBook")
    await pair_computer(client, COMPUTER2, "macbook")
    names = [c["name"] for c in await db.list_computers()]
    assert names == ["MacBook", "macbook 2"]


# --- database rules ---

async def test_default_rules(test_db):
    await db.save_computer(COMPUTER, "A", "h1")
    await db.save_computer(COMPUTER2, "B", "h2")
    assert [c["is_default"] for c in await db.list_computers()] == [True, False]
    assert await db.set_default_computer(COMPUTER2) is True
    assert [c["is_default"] for c in await db.list_computers()] == [False, True]
    assert await db.set_default_computer("nope") is False
    assert await db.delete_computer(COMPUTER2) is True
    assert [c["id"] for c in await db.list_computers() if c["is_default"]] == [COMPUTER]
    assert await db.delete_computer(COMPUTER2) is False


async def test_rename(test_db):
    await db.save_computer(COMPUTER, "A", "h1")
    await db.save_computer(COMPUTER2, "B", "h2")
    assert await db.rename_computer(COMPUTER, "b") == "taken"
    assert await db.rename_computer(COMPUTER, "A") == "ok"
    assert await db.rename_computer("nope", "C") == "missing"


async def test_touch_and_get(test_db):
    await db.save_computer(COMPUTER, "A", "h1")
    await db.touch_computer(COMPUTER)
    assert (await db.list_computers())[0]["last_seen"] is not None
    assert await db.get_computer("nope") is None


# --- WebSocket ---

async def test_wrong_token_is_refused_before_accept(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("right"))
    with pytest.raises(websockets.InvalidStatus) as e:
        await connect_ws(link_url, "wrong")
    assert e.value.response.status_code == 403
    ws = await connect_ws(link_url, "right")
    await ws.close()


async def test_replaced_link_closes_old_and_keeps_new(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    old = await connect_ws(link_url, "tok")
    await wait_online()
    new = await connect_ws(link_url, "tok")
    with pytest.raises(websockets.ConnectionClosed) as e:
        await asyncio.wait_for(old.recv(), 2)
    assert e.value.rcvd.code == 1008
    await asyncio.sleep(0.05)
    assert computers.online(COMPUTER)  # the old link's cleanup did not remove the new one
    task = asyncio.create_task(computers.run(COMPUTER, "mute"))
    await reply(new, {"ok": True})
    assert await task == {"ok": True}
    await new.close()


async def test_removed_computer_is_disconnected_and_refused(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    assert await computers.remove(COMPUTER) is True
    with pytest.raises(websockets.ConnectionClosed) as e:
        await asyncio.wait_for(ws.recv(), 2)
    assert e.value.rcvd.code == 1008
    with pytest.raises(websockets.InvalidStatus):
        await connect_ws(link_url, "tok")


async def test_malformed_messages_are_ignored(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    for junk in ["not json", "[1]", '{"id": "x", "ok": true}', '{"id": true, "ok": true}', b"\x00\x01"]:
        await ws.send(junk)
    task = asyncio.create_task(computers.run(COMPUTER, "mute"))
    await reply(ws, {"ok": True})
    assert await task == {"ok": True}
    await ws.close()


async def test_run_sends_increasing_ids(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    for expected in (1, 2):
        task = asyncio.create_task(computers.run(COMPUTER, "volume_up"))
        message = json.loads(await asyncio.wait_for(ws.recv(), 2))
        assert message == {"id": expected, "action": "volume_up"}
        await ws.send(json.dumps({"id": expected, "ok": True}))
        assert await task == {"ok": True}
    await ws.close()


async def test_run_timeout(test_db, link_url, monkeypatch):
    monkeypatch.setattr(computers, "ANSWER_SECONDS", 0.2)
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    assert await computers.run(COMPUTER, "mute") == {"ok": False, "error": "timeout"}
    await ws.close()


async def test_run_offline(test_db, link_url):
    assert await computers.run(COMPUTER, "mute") == {"ok": False, "error": "offline"}


async def test_disconnect_during_wait_fails_at_once(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    task = asyncio.create_task(computers.run(COMPUTER, "mute"))
    await asyncio.wait_for(ws.recv(), 2)
    await ws.close()
    assert await asyncio.wait_for(task, 2) == {"ok": False, "error": "offline"}


async def test_unknown_action_is_not_sent(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    assert await computers.run(COMPUTER, "explode") == {"ok": False, "error": "unknown_action"}
    task = asyncio.create_task(computers.run(COMPUTER, "mute"))
    message = json.loads(await asyncio.wait_for(ws.recv(), 2))
    assert message == {"id": 1, "action": "mute"}  # no id was used by the unknown action
    await ws.send(json.dumps({"id": 1, "ok": True}))
    await task
    await ws.close()


async def test_answers_are_cleaned(test_db, link_url):
    await db.save_computer(COMPUTER, "A", computers._hash("tok"))
    ws = await connect_ws(link_url, "tok")
    await wait_online()
    task = asyncio.create_task(computers.run(COMPUTER, "open_app", app="Spotify"))
    await reply(ws, {
        "ok": False, "error": "app_not_found",
        "similar": ["Spo\x07tify" + "x" * 100, 5, "a", "b", "c", "d", "e"],
    })
    result = await task
    assert result["error"] == "app_not_found"
    assert len(result["similar"]) == 5
    assert all(len(s) <= 64 and "\x07" not in s for s in result["similar"])
    task = asyncio.create_task(computers.run(COMPUTER, "mute"))
    await reply(ws, {"ok": False, "error": "boom"})
    assert await task == {"ok": False, "error": "failed"}
    await ws.close()


def test_tool_lists_actions_and_names():
    definition = computers.tool(["MacBook", "Studio"])
    assert definition["type"] == "function"
    function = definition["function"]
    assert function["name"] == "control_computer"
    properties = function["parameters"]["properties"]
    assert properties["action"]["enum"] == sorted(computers.ACTIONS)
    assert properties["computer"]["enum"] == ["MacBook", "Studio"]
    assert properties["level"]["type"] == "integer" and properties["level"]["maximum"] == 100
    assert function["parameters"]["required"] == ["action"]
