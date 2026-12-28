import asyncio
import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app import api, auth, boards, db, live
from app.config import settings
from app.main import app

BASE = "http://192.168.1.10:8001"
HOST = "http://localhost"
DEVICE = "aa:bb:cc:dd:ee:ff"
CLIENT = "client-1"
PASSWORD = "correct horse"
REPORT = {"volume": 70, "brightness": 100, "battery": 80, "rssi": -55, "firmware": "2.6.1",
          "timer": None, "ringing": False}


@pytest.fixture(autouse=True)
def short_times(monkeypatch):
    monkeypatch.setattr(live, "HOLD_SECONDS", 0.1)
    live._devices.clear()
    boards._pending.clear()
    boards._sockets.clear()
    yield
    live._devices.clear()
    boards._pending.clear()
    boards._sockets.clear()


@pytest_asyncio.fixture
async def device(test_db):
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url=BASE) as c:
        yield c


@pytest_asyncio.fixture
async def page(test_db, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    auth._failures.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST, headers={"Origin": HOST}) as c:
        assert (await c.post("/api/login", json={"password": PASSWORD}, headers={"Origin": HOST})).status_code == 204
        yield c


async def pair(c: AsyncClient, device=DEVICE, client=CLIENT) -> str:
    headers = {"Device-Id": device, "Client-Id": client}
    code = (await c.post("/xiaozhi/ota/", headers=headers)).json()["activation"]["code"]
    assert await boards.approve(code) == device
    return (await c.post("/xiaozhi/ota/", headers=headers)).json()["websocket"]["token"]


async def report(c: AsyncClient, token: str, device=DEVICE, **changes):
    headers = {"Device-Id": device, "Authorization": f"Bearer {token}"}
    return await c.post("/xiaozhi/status", json={**REPORT, **changes}, headers=headers)


async def held(c: AsyncClient, token: str, monkeypatch) -> asyncio.Task:
    """A report that the server is holding. It stays held until a command or live.drop() frees it."""
    monkeypatch.setattr(live, "HOLD_SECONDS", 10)
    task = asyncio.create_task(report(c, token))
    async with asyncio.timeout(10):
        while DEVICE not in live._devices or live._devices[DEVICE].waiter is None:
            await asyncio.sleep(0.005)
    return task


# --- the module

async def test_queued_command_frees_the_waiting_request():
    waiting = asyncio.create_task(live.wait(DEVICE, REPORT))
    await asyncio.sleep(0)
    live.queue(DEVICE, {"volume": 30})
    ticket = await asyncio.wait_for(waiting, 5)
    assert live.take(DEVICE, ticket) == {"volume": 30}


async def test_no_command_answers_after_the_wait():
    ticket = await live.wait(DEVICE, REPORT)
    assert live.take(DEVICE, ticket) == {}


async def test_newer_request_frees_the_older_one():
    older = asyncio.create_task(live.wait(DEVICE, REPORT))
    await asyncio.sleep(0)
    newer = await live.wait(DEVICE, REPORT)
    old_ticket = await older
    assert live.take(DEVICE, old_ticket) == {}
    live.queue(DEVICE, {"volume": 20})
    assert live.take(DEVICE, newer) == {"volume": 20}


async def test_last_value_wins_and_wake_and_sleep_remove_each_other():
    live.queue(DEVICE, {"volume": 30, "brightness": 50})
    live.queue(DEVICE, {"volume": 40})
    live.queue(DEVICE, {"wake": True})
    live.queue(DEVICE, {"sleep": True})
    ticket = await live.wait(DEVICE, REPORT)
    assert live.take(DEVICE, ticket) == {"volume": 40, "brightness": 50, "sleep": True}


async def test_old_command_is_dropped(monkeypatch):
    live.queue(DEVICE, {"stop_ringing": True})
    monkeypatch.setattr(live, "COMMAND_TTL", 0.05)
    await asyncio.sleep(0.1)
    ticket = await live.wait(DEVICE, REPORT)
    assert live.take(DEVICE, ticket) == {}


async def test_command_sent_between_two_requests_is_delivered_by_the_next():
    first = await live.wait(DEVICE, REPORT)
    assert live.take(DEVICE, first) == {}
    live.queue(DEVICE, {"volume": 10})
    second = await live.wait(DEVICE, REPORT)
    assert live.take(DEVICE, second) == {"volume": 10}


async def test_cancelled_request_releases_its_mark():
    waiting = asyncio.create_task(live.wait(DEVICE, REPORT))
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert live._devices[DEVICE].waiter is None


async def test_session_that_ends_does_not_remove_a_newer_one():
    first, second = object(), object()
    live.register(DEVICE, first)
    live.register(DEVICE, second)
    live.unregister(DEVICE, first)
    assert live.session_of(DEVICE) is second
    live.unregister(DEVICE, second)
    assert live.session_of(DEVICE) is None


async def test_drop_frees_the_request_and_writes_nothing():
    waiting = asyncio.create_task(live.wait(DEVICE, REPORT))
    await asyncio.sleep(0)
    live.drop(DEVICE)
    ticket = await asyncio.wait_for(waiting, 5)
    assert live.take(DEVICE, ticket) == {}
    assert live.snapshot(DEVICE) is None


async def test_drop_on_unknown_board_does_not_create_it():
    live.drop("never-seen")
    assert "never-seen" not in live._devices


async def test_text_is_taken_once_and_expires(monkeypatch):
    live.put_text(DEVICE, "ciao")
    assert live.take_text(DEVICE) == "ciao"
    assert live.take_text(DEVICE) is None
    live.put_text(DEVICE, "vecchio")
    monkeypatch.setattr(live, "COMMAND_TTL", 0.05)
    await asyncio.sleep(0.1)
    assert live.take_text(DEVICE) is None


async def test_online_and_snapshot_follow_the_report_age(monkeypatch):
    assert not live.online(DEVICE) and live.snapshot(DEVICE) is None
    ticket = await live.wait(DEVICE, REPORT)
    assert live.online(DEVICE)
    assert live.snapshot(DEVICE) == {**REPORT, "awake": False}
    live.take(DEVICE, ticket)
    monkeypatch.setattr(live, "ONLINE_SECONDS", 0)
    assert not live.online(DEVICE)


async def test_snapshot_says_awake_while_a_session_is_open():
    live.register(DEVICE, object())
    await live.wait(DEVICE, REPORT)
    assert live.snapshot(DEVICE)["awake"] is True


# --- the board's request

async def test_report_without_token_is_refused(device, test_db):
    await pair(device)
    assert (await report(device, "wrong-token")).status_code == 401
    assert (await device.post("/xiaozhi/status", json=REPORT, headers={"Device-Id": DEVICE})).status_code == 401


@pytest.mark.parametrize("changes", [
    {"volume": "70"}, {"volume": 101}, {"brightness": -1}, {"battery": 101}, {"rssi": 1},
    {"timer": 86401}, {"ringing": "yes"}, {"firmware": "x" * 33}, {"volume": None},
])
async def test_bad_values_are_refused_without_echo(device, test_db, changes):
    token = await pair(device)
    r = await report(device, token, **changes)
    assert r.status_code == 422
    assert r.json() == {"error": "invalid_input"}


async def test_status_request_gets_the_queued_command(device, test_db):
    token = await pair(device)
    live.queue(DEVICE, {"volume": 30, "wake": True})
    r = await report(device, token)
    assert r.json() == {"llm": "ok", "commands": {"volume": 30, "wake": True}}
    assert live.snapshot(DEVICE)["volume"] == 70


async def test_missing_key_is_reported_with_commands(device, test_db, monkeypatch):
    token = await pair(device)
    monkeypatch.setattr(settings, "llm_api_key", None)
    r = await report(device, token)
    assert r.json() == {"llm": "missing_key", "commands": {}}


async def test_database_error_keeps_the_commands(device, test_db, monkeypatch):
    token = await pair(device)
    live.queue(DEVICE, {"volume": 55})

    async def broken():
        raise RuntimeError("db down")

    monkeypatch.setattr(boards, "get_llm_config", broken)
    with pytest.raises(RuntimeError):
        await report(device, token)
    assert live.take(DEVICE, await live.wait(DEVICE, REPORT)) == {"volume": 55}


async def test_removing_a_board_frees_its_request(device, test_db, monkeypatch):
    token = await pair(device)
    waiting = await held(device, token, monkeypatch)
    await boards.remove(DEVICE)
    r = await asyncio.wait_for(waiting, 5)
    assert r.json() == {"llm": "ok", "commands": {}}
    assert live.snapshot(DEVICE) is None


# --- the page's routes

async def test_boards_list_shows_live_data(page, device, test_db, monkeypatch):
    token = await pair(device)
    assert (await page.get("/api/boards")).json()[0]["live"] is None
    waiting = await held(device, token, monkeypatch)
    assert (await page.get("/api/boards")).json()[0]["live"] == {**REPORT, "awake": False}
    live.drop(DEVICE)
    await waiting


async def test_dashboard_command_carries_the_weather(page, device, test_db, monkeypatch):
    async def forecast():
        return {"citta": "Forlì", "condizione": "Sereno", "condizione_en": "Clear", "icona": "sun",
                "temperatura": 12, "massima": 15, "minima": 8, "probabilita_pioggia": None}

    monkeypatch.setattr(api.weather, "saved_forecast", forecast)
    token = await pair(device)
    for name in ("orologio", "none", "meteo"):
        waiting = await held(device, token, monkeypatch)
        assert (await page.post(f"/api/boards/{DEVICE}/command", json={"dashboard": name})).status_code == 204
        sent = (await waiting).json()["commands"]["dashboard"]
        assert sent["name"] == name
        assert ("data" in sent) == (name == "meteo")
    data = json.loads(sent["data"])
    assert (data["city"], data["text"], data["icon"], data["rain"]) == ("Forlì", "Clear", "sun", None)


async def test_dashboard_command_carries_the_usage_and_the_status(page, device, test_db, monkeypatch):
    await db.add_usage("m", "https://example.com/v1", 900, 100, None)
    token = await pair(device)
    data = {}
    for name in ("consumi", "stato"):
        waiting = await held(device, token, monkeypatch)
        assert (await page.post(f"/api/boards/{DEVICE}/command", json={"dashboard": name})).status_code == 204
        sent = (await waiting).json()["commands"]["dashboard"]
        assert sent["name"] == name
        data[name] = json.loads(sent["data"])
    assert [row[1] for row in data["consumi"]["rows"][:2]] == ["1", "1.0k"]
    assert [gauge["text"] for gauge in data["stato"]["gauges"]] == ["100%", "80%", "~0.7 W"]


async def test_dashboard_command_without_weather(page, device, test_db, monkeypatch):
    async def forecast():
        raise api.weather.WeatherUnavailable

    monkeypatch.setattr(api.weather, "saved_forecast", forecast)
    token = await pair(device)
    await report(device, token)
    r = await page.post(f"/api/boards/{DEVICE}/command", json={"dashboard": "meteo"})
    assert (r.status_code, r.json()["error"]) == (503, "weather_unavailable")
    assert live._devices[DEVICE].commands == {}


async def test_command_reaches_the_waiting_board(page, device, test_db, monkeypatch):
    token = await pair(device)
    assert (await page.post(f"/api/boards/{DEVICE}/command", json={"volume": 20})).status_code == 409
    waiting = await held(device, token, monkeypatch)
    r = await page.post(f"/api/boards/{DEVICE}/command", json={"volume": 20, "brightness": 10})
    assert r.status_code == 204
    assert (await waiting).json()["commands"] == {"volume": 20, "brightness": 10}


@pytest.mark.parametrize("body", [
    {}, {"volume": 101}, {"brightness": 9}, {"wake": False}, {"wake": "yes"}, {"reboot": True}, {"volume": "50"},
    {"dashboard": "timer"},
])
async def test_bad_command_is_refused(page, device, test_db, body):
    await pair(device)
    r = await page.post(f"/api/boards/{DEVICE}/command", json=body)
    assert r.status_code == 422 and r.json()["error"] == "invalid_input"


async def test_unknown_board_is_404_and_unpaired_is_409(page, device, test_db):
    assert (await page.post("/api/boards/nope/command", json={"wake": True})).status_code == 404
    assert (await page.post("/api/boards/nope/message", json={"text": "ciao"})).status_code == 404
    await pair(device)
    r = await page.post(f"/api/boards/{DEVICE}/message", json={"text": "ciao"})
    assert r.status_code == 409 and r.json() == {"error": "board_offline"}


async def test_message_without_session_is_held_and_wakes_the_board(page, device, test_db, monkeypatch):
    token = await pair(device)
    waiting = await held(device, token, monkeypatch)
    r = await page.post(f"/api/boards/{DEVICE}/message", json={"text": "  che ore sono  "})
    assert r.status_code == 204
    assert (await waiting).json()["commands"] == {"wake": True}
    assert live.take_text(DEVICE) == "che ore sono"


async def test_message_with_session_goes_to_the_session(page, device, test_db, monkeypatch):
    token = await pair(device)
    asked = []

    class Fake:
        async def ask(self, text):
            asked.append(text)

    waiting = await held(device, token, monkeypatch)
    live.register(DEVICE, Fake())
    assert (await page.post(f"/api/boards/{DEVICE}/message", json={"text": "ciao"})).status_code == 204
    assert asked == ["ciao"]
    live.drop(DEVICE)
    await waiting


@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
async def test_bad_message_is_refused(page, device, test_db, text):
    await pair(device)
    r = await page.post(f"/api/boards/{DEVICE}/message", json={"text": text})
    assert r.status_code == 422 and r.json()["error"] == "invalid_input"
