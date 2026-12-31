import asyncio
import hashlib
import json

import psycopg
import pytest

from app import boards, db, live, updates
from app import firmware as sources
from test_live import DEVICE, HOST, device, page, pair, report  # noqa: F401 (fixtures)

OLD, NEW = "0.9.0", "1.0.0"
OLD_ASSETS = "0" * 64
APP = b"app-image" * 200
ASSETS = b"assets" * 50
ASSETS_SHA = hashlib.sha256(ASSETS).hexdigest()
BOOTLOADER, PARTITIONS, OTADATA = b"bootloader" * 30, b"partitions" * 30, b"otadata" * 30
PARTS = {  # name -> (address, bytes), the layout of the published manifest
    "bootloader": (0, BOOTLOADER),
    "partitions": (0x8000, PARTITIONS),
    "otadata": (0xF000, OTADATA),
    "app": (0x20000, APP),
    "assets": (0x900000, ASSETS),
}
UPDATE = "/api/boards/aa%3Abb%3Acc%3Add%3Aee%3Aff/update"
BODY = {"source": "local"}
LOCAL = "1.0.0-local.1"
BUILDING = {"state": "building", "percent": 40, "version": None, "error": None}
BUILT = {"state": "done", "percent": 100, "version": NEW, "error": None}
OFF_STATE = {"state": "off", "percent": 0, "version": None, "error": None}
IDLE_STATE = {"state": "idle", "percent": 0, "version": None, "error": None}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(live, "HOLD_SECONDS", 0.1)
    monkeypatch.setattr(sources, "BUILDER_URL", "http://127.0.0.1:1")  # refused at once: no builder here

    def reset():
        live._devices.clear()
        updates._updates.clear()
        updates._tickets.clear()

    reset()
    yield
    reset()


def write_bundle(folder, version=NEW) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"version": version}
    for name, (address, data) in PARTS.items():
        (folder / f"{name}.bin").write_bytes(data)
        manifest[name] = {"file": f"{name}.bin", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "address": address}
    (folder / "firmware.json").write_text(json.dumps(manifest))


def add_local_build(tmp_path, version=LOCAL) -> None:
    write_bundle(tmp_path / "local" / version, version=version)
    (tmp_path / "local" / "latest").write_text(version)


@pytest.fixture(autouse=True)
def builder(monkeypatch):
    """The builder of the tests: `states` are its answers in turn, the last one repeats."""
    states = [BUILT]

    async def start_build():
        return BUILDING

    async def builder_state():
        return states.pop(0) if len(states) > 1 else states[0]

    monkeypatch.setattr(sources, "start_build", start_build)
    monkeypatch.setattr(sources, "builder_state", builder_state)
    monkeypatch.setattr(updates, "POLL", 0)
    return states


@pytest.fixture
def firmware(tmp_path, monkeypatch):
    add_local_build(tmp_path, NEW)
    monkeypatch.setattr(sources, "FIRMWARE_DIR", tmp_path)
    return sources.find("local", NEW)


async def post_update(page, body=BODY):
    """Starts an update, then waits until the server has built or downloaded it and sent it."""
    r = await page.post(UPDATE, json=body)
    if (entry := updates._updates.get(DEVICE)) is not None and entry.task is not None:
        await entry.task
    return r


async def online_board(device, firmware: str, assets: str | None, **changes) -> str:
    token = await pair(device)
    await report(device, token, firmware=firmware, assets=assets, **changes)
    return token


def backdate_reboot() -> None:
    updates._updates[DEVICE].finished_at -= 10  # the board booted some seconds after the last byte


def backdate_command(seconds: float = 31) -> None:
    updates._updates[DEVICE].at -= seconds  # the board had its 30 s to pick the command up


async def flash_app(page, device, token) -> None:
    """Start the update, let the board take the app and reboot into it."""
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 200
    backdate_reboot()  # the caller's next report, from the new version, gets the assets command


# --- refusals

@pytest.mark.parametrize("body", [
    {"source": "local", "version": NEW},  # a local update builds its own version
    {"source": "github"},
    {"source": "github", "version": "1.0"},
])
async def test_version_is_required_for_github_and_refused_for_local(page, device, firmware, body):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE, json=body)).status_code == 422
    assert not updates.in_progress(DEVICE)


async def test_unpaired_board_is_404_and_offline_is_409(page, device, firmware):
    assert (await post_update(page)).status_code == 404
    await pair(device)
    r = await post_update(page)
    assert (r.status_code, r.json()) == (409, {"error": "board_offline"})


async def test_second_update_while_one_runs_is_refused(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    r = await post_update(page)
    assert (r.status_code, r.json()) == (409, {"error": "already_updating"})


async def test_old_firmware_needs_the_cable(page, device, firmware):
    await online_board(device, OLD, None)
    r = await post_update(page)
    assert (r.status_code, r.json()) == (409, {"error": "needs_cable"})


@pytest.mark.parametrize("changes, code", [
    ({"timer": 30}, "board_busy"),
    ({"ringing": True}, "board_busy"),
    ({"battery": 29}, "battery_low"),
    ({"battery": 29, "charging": False, "usb": False}, "battery_low"),
])
async def test_busy_or_low_battery_is_refused(page, device, firmware, changes, code):
    await online_board(device, OLD, OLD_ASSETS, **changes)
    r = await post_update(page)
    assert (r.status_code, r.json()) == (409, {"error": code})


async def test_low_battery_on_usb_is_allowed(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS, battery=29, usb=True)
    assert (await post_update(page)).status_code == 204


async def test_open_conversation_is_busy(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS)
    live.register(DEVICE, object())
    r = await post_update(page)
    assert (r.status_code, r.json()) == (409, {"error": "board_busy"})


async def test_request_from_another_site_is_refused(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS)
    r = await page.post(UPDATE, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


# --- the download

async def test_unknown_ticket_is_404(device, test_db):
    assert (await device.get("/xiaozhi/firmware/nope")).status_code == 404


async def test_expired_ticket_is_404(page, device, firmware, monkeypatch):
    token = await online_board(device, OLD, OLD_ASSETS)
    monkeypatch.setattr(updates, "TICKET_TTL", -1)
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 404


async def test_whole_update_app_then_assets(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    assert await db.updating_ids() == [(DEVICE, f"local {NEW}")]
    r = await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)
    assert r.json()["commands"]["update"]["version"] == NEW
    app = r.json()["commands"]["update"]["app"]
    got = await device.get(app)
    assert got.content == APP
    assert got.headers["content-length"] == str(len(APP))
    assert got.headers["content-type"] == "application/octet-stream"
    assert (await device.get(app)).status_code == 404  # one use
    view = (await page.get("/api/boards")).json()[0]["update"]
    assert (view["stage"], view["progress"]) == ("restart", 100)

    backdate_reboot()
    r = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assets = r.json()["commands"]["update"]["assets"]
    assert (await device.get(assets)).content == ASSETS

    assert (await report(device, token, firmware=NEW, assets=ASSETS_SHA, uptime=6)).json()["commands"] == {}
    view = (await page.get("/api/boards")).json()[0]["update"]
    assert (view["done"], view["stage"], view["error"], view["installed"]) == (True, None, None, NEW)
    assert await db.updating_ids() == []


async def test_reinstall_with_the_same_assets_sends_no_assets(page, device, firmware, test_db):
    token = await online_board(device, NEW, ASSETS_SHA)
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=NEW, assets=ASSETS_SHA)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 200
    backdate_reboot()
    assert (await report(device, token, firmware=NEW, assets=ASSETS_SHA, uptime=5)).json()["commands"] == {}
    assert (await page.get("/api/boards")).json()[0]["update"]["done"] is True
    assert await db.updating_ids() == []


async def test_cut_download_fails(page, device, firmware, test_db, monkeypatch):
    monkeypatch.setattr(updates, "CHUNK", 100)
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    update, part = updates.take(app.rsplit("/", 1)[1])
    chunks = updates.stream(update, part)
    await chunks.__anext__()  # the board drops the connection after one chunk
    await chunks.aclose()
    await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assert (await page.get("/api/boards")).json()[0]["update"]["error"] == "download_failed"
    assert await db.updating_ids() == []


async def test_image_that_does_not_boot_fails(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    await device.get(app)
    await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=100000)  # no reboot after the download
    assert updates._updates[DEVICE].error == "download_failed"


async def test_old_version_after_the_reboot_is_rolled_back(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    await device.get(app)
    backdate_reboot()
    await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=5)
    assert updates._updates[DEVICE].error == "rolled_back"


# --- the assets

async def test_empty_assets_report_waits(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    assert (await report(device, token, firmware=NEW, assets="", uptime=5)).json()["commands"] == {}
    assert updates._updates[DEVICE].error is None
    r = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assert "assets" in r.json()["commands"]["update"]


async def test_assets_wait_for_the_conversation(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    session = object()
    live.register(DEVICE, session)
    assert (await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)).json()["commands"] == {}
    live.unregister(DEVICE, session)
    r = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assert "assets" in r.json()["commands"]["update"]


async def test_assets_are_retried_with_new_tickets_then_fail(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    first = (await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)).json()["commands"]["update"]["assets"]
    # Still inside the 30 s the board has to pick the command up: nothing new is sent.
    assert (await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=1000)).json()["commands"] == {}
    for _ in range(2):
        backdate_command()
        assets = (await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=1000)).json()["commands"]
        second = assets["update"]["assets"]
        assert second != first
        assert (await device.get(first)).status_code == 404  # the old ticket is gone
        first = second
    backdate_command()
    assert (await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=1000)).json()["commands"] == {}
    assert updates._updates[DEVICE].error == "assets_failed"
    assert await db.updating_ids() == []


# --- restart and silence

async def test_restart_repairs_the_assets_without_a_message(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    updates._updates.clear()
    await updates.restore(await db.updating_ids())
    assert (await page.get("/api/boards")).json()[0]["update"]["stage"] == "restart"
    r = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assert "assets" in r.json()["commands"]["update"]
    assert (await report(device, token, firmware=NEW, assets=ASSETS_SHA, uptime=6)).json()["commands"] == {}
    assert (await page.get("/api/boards")).json()[0]["update"] == {
        "installed": NEW, "needs_cable": False, "source": None,
        "stage": None, "progress": None, "error": None, "log": None, "done": False}
    assert await db.updating_ids() == []


async def test_restart_with_the_old_version_is_interrupted(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    updates._updates.clear()
    await updates.restore(await db.updating_ids())
    await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=5)
    assert updates._updates[DEVICE].error == "interrupted"
    assert await db.updating_ids() == []


async def test_silent_board_gets_no_answer(page, device, firmware, test_db):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    updates._updates[DEVICE].active_at -= 901
    assert (await page.get("/api/boards")).json()[0]["update"]["error"] == "no_answer"
    assert await db.updating_ids() == []


async def test_removing_the_board_drops_its_update(page, device, firmware, test_db, builder):
    await online_board(device, OLD, OLD_ASSETS)
    builder[:] = [BUILDING]  # never done: the update is still being built
    assert (await page.post(UPDATE, json=BODY)).status_code == 204
    task = updates._updates[DEVICE].task
    await boards.remove(DEVICE)
    assert DEVICE not in updates._updates
    assert not updates._tickets
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_database_error_at_the_start_leaves_no_update(page, device, firmware, monkeypatch):
    await online_board(device, OLD, OLD_ASSETS)

    async def broken(device_id, target):  # storing the target fails, clearing it works
        if target is not None:
            raise psycopg.OperationalError("down")

    monkeypatch.setattr(db, "set_updating", broken)
    assert (await post_update(page)).status_code == 204
    assert (updates._updates[DEVICE].stage, updates._updates[DEVICE].error) == ("app", "interrupted")
    assert not updates.in_progress(DEVICE)


async def test_local_update_builds_then_installs(page, device, firmware, test_db, builder):
    token = await online_board(device, OLD, OLD_ASSETS)
    builder[:] = [BUILDING, BUILT]
    assert (await post_update(page)).status_code == 204
    assert await db.updating_ids() == [(DEVICE, f"local {NEW}")]
    r = await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)
    assert r.json()["commands"]["update"]["version"] == NEW


async def test_build_is_shown_and_writes_nothing(page, device, firmware, test_db, builder):
    token = await online_board(device, OLD, OLD_ASSETS)
    builder[:] = [BUILDING]
    assert (await page.post(UPDATE, json=BODY)).status_code == 204
    await asyncio.sleep(0.05)  # the build runs meanwhile
    view = (await page.get("/api/boards")).json()[0]["update"]
    assert (view["stage"], view["progress"], view["source"], view["error"]) == ("build", 40, "local", None)
    assert await db.updating_ids() == []
    # A report from the old version while the build runs gets no command and no verdict.
    assert (await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)).json()["commands"] == {}
    assert updates._updates[DEVICE].error is None
    updates.drop(DEVICE)


async def test_failed_build_keeps_its_log(page, device, firmware, builder):
    await online_board(device, OLD, OLD_ASSETS)
    builder[:] = [{"state": "failed", "percent": 30, "version": None, "error": "undefined reference to foo"}]
    assert (await post_update(page)).status_code == 204
    view = (await page.get("/api/boards")).json()[0]["update"]
    assert (view["error"], view["log"], view["stage"], view["source"]) == ("build_failed", "undefined reference to foo", None, None)
    assert await db.updating_ids() == []


async def test_builder_off_at_the_start_fails(page, device, firmware, monkeypatch):
    async def no_builder():
        return None

    monkeypatch.setattr(sources, "start_build", no_builder)
    await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    assert updates._updates[DEVICE].error == "builder_off"


@pytest.mark.parametrize("states", [[OFF_STATE] * 10, [IDLE_STATE]])
async def test_build_lost_fails(page, device, firmware, builder, states):
    await online_board(device, OLD, OLD_ASSETS)
    builder[:] = states
    assert (await post_update(page)).status_code == 204
    assert updates._updates[DEVICE].error == "builder_lost"


async def test_builder_missing_a_few_answers_is_not_lost(page, device, firmware, test_db, builder):
    token = await online_board(device, OLD, OLD_ASSETS)
    builder[:] = [OFF_STATE] * 3 + [BUILT]
    assert (await post_update(page)).status_code == 204
    assert (await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)).json()["commands"]["update"]["version"] == NEW


async def test_busy_board_is_waited_for(page, device, firmware, test_db, monkeypatch):
    token = await online_board(device, OLD, OLD_ASSETS)
    session = object()

    async def busy_start():  # the board starts a conversation while the build runs
        live.register(DEVICE, session)
        asyncio.get_running_loop().call_later(0.05, live.unregister, DEVICE, session)
        return BUILDING

    monkeypatch.setattr(sources, "start_build", busy_start)
    monkeypatch.setattr(updates, "POLL", 0.01)
    assert (await post_update(page)).status_code == 204
    assert (await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)).json()["commands"]["update"]["version"] == NEW


async def test_busy_board_past_the_wait_fails(page, device, firmware, monkeypatch):
    await online_board(device, OLD, OLD_ASSETS)
    session = object()

    async def busy_start():
        live.register(DEVICE, session)
        return BUILDING

    monkeypatch.setattr(sources, "start_build", busy_start)
    monkeypatch.setattr(updates, "BUSY_WAIT", 0)
    assert (await post_update(page)).status_code == 204
    assert updates._updates[DEVICE].error == "board_busy"


async def test_assets_wait_for_the_timer(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS, uptime=100)
    await flash_app(page, device, token)
    answer = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5, timer=60)
    assert "update" not in answer.json()["commands"]
    answer = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=6)
    assert "assets" in answer.json()["commands"]["update"]


async def test_new_local_build_is_listed_without_a_restart(page, device, firmware, tmp_path):
    add_local_build(tmp_path)
    assert (await page.get("/api/firmware")).json()["local"]["version"] == LOCAL


async def test_build_and_restart_keep_the_version_of_the_update(page, device, firmware, test_db, tmp_path):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    add_local_build(tmp_path)
    assert updates._updates[DEVICE].bundle.version == NEW
    updates._updates.clear()
    await updates.restore(await db.updating_ids())
    assert updates._updates[DEVICE].bundle.version == NEW


async def test_restart_without_the_version_clears_the_update(page, device, firmware, test_db):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await post_update(page)).status_code == 204
    updates._updates.clear()
    await db.set_updating(DEVICE, "local 9.9.9")
    await updates.restore(await db.updating_ids())
    assert DEVICE not in updates._updates
    assert await db.updating_ids() == []
