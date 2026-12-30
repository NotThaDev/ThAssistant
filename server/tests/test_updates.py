import hashlib
import json

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient

from app import boards, db, live, updates
from app.main import app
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


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(live, "HOLD_SECONDS", 0.1)

    def reset():
        live._devices.clear()
        updates._updates.clear()
        updates._tickets.clear()

    reset()
    yield
    reset()


def write_bundle(folder, version=NEW) -> None:
    manifest = {"version": version}
    for name, (address, data) in PARTS.items():
        (folder / f"{name}.bin").write_bytes(data)
        manifest[name] = {"file": f"{name}.bin", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "address": address}
    (folder / "firmware.json").write_text(json.dumps(manifest))


@pytest.fixture
def firmware(tmp_path, monkeypatch):
    write_bundle(tmp_path)
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    monkeypatch.setattr(updates, "bundle", updates.load())
    return updates.bundle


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
    assert (await page.post(UPDATE)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=100)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 200
    backdate_reboot()  # the caller's next report, from the new version, gets the assets command


# --- the bundle

def test_load_without_manifest_version_or_file(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    assert updates.load() is None
    write_bundle(tmp_path, version=None)
    assert updates.load() is None
    write_bundle(tmp_path)
    (tmp_path / "assets.bin").unlink()
    assert updates.load() is None


def test_load_refuses_a_manifest_without_one_part(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    write_bundle(tmp_path)
    manifest = json.loads((tmp_path / "firmware.json").read_text())
    del manifest["otadata"]
    (tmp_path / "firmware.json").write_text(json.dumps(manifest))
    assert updates.load() is None


def test_load_refuses_a_file_of_another_size(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    write_bundle(tmp_path)
    (tmp_path / "app.bin").write_bytes(b"short")
    assert updates.load() is None
    assert "app.bin" in caplog.text


def test_load_reads_the_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    write_bundle(tmp_path)
    loaded = updates.load()
    assert loaded.version == NEW
    assert (loaded.app.size, loaded.assets.sha256) == (len(APP), ASSETS_SHA)


# --- refusals

async def test_no_firmware_published(page, device, firmware, tmp_path):
    (tmp_path / "firmware.json").write_text('{"version": null}')
    await online_board(device, OLD, OLD_ASSETS)
    r = await page.post(UPDATE)
    assert (r.status_code, r.json()) == (503, {"error": "no_firmware"})


async def test_unpaired_board_is_404_and_offline_is_409(page, device, firmware):
    assert (await page.post(UPDATE)).status_code == 404
    await pair(device)
    r = await page.post(UPDATE)
    assert (r.status_code, r.json()) == (409, {"error": "board_offline"})


async def test_second_update_while_one_runs_is_refused(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
    r = await page.post(UPDATE)
    assert (r.status_code, r.json()) == (409, {"error": "already_updating"})


async def test_old_firmware_needs_the_cable(page, device, firmware):
    await online_board(device, OLD, None)
    r = await page.post(UPDATE)
    assert (r.status_code, r.json()) == (409, {"error": "needs_cable"})


@pytest.mark.parametrize("changes, code", [
    ({"timer": 30}, "board_busy"),
    ({"ringing": True}, "board_busy"),
    ({"battery": 29}, "battery_low"),
    ({"battery": 29, "charging": False, "usb": False}, "battery_low"),
])
async def test_busy_or_low_battery_is_refused(page, device, firmware, changes, code):
    await online_board(device, OLD, OLD_ASSETS, **changes)
    r = await page.post(UPDATE)
    assert (r.status_code, r.json()) == (409, {"error": code})


async def test_low_battery_on_usb_is_allowed(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS, battery=29, usb=True)
    assert (await page.post(UPDATE)).status_code == 204


async def test_open_conversation_is_busy(page, device, firmware):
    await online_board(device, OLD, OLD_ASSETS)
    live.register(DEVICE, object())
    r = await page.post(UPDATE)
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
    assert (await page.post(UPDATE)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 404


async def test_whole_update_app_then_assets(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
    assert await db.updating_ids() == [DEVICE]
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
    assert (await page.post(UPDATE)).status_code == 204
    app = (await report(device, token, firmware=NEW, assets=ASSETS_SHA)).json()["commands"]["update"]["app"]
    assert (await device.get(app)).status_code == 200
    backdate_reboot()
    assert (await report(device, token, firmware=NEW, assets=ASSETS_SHA, uptime=5)).json()["commands"] == {}
    assert (await page.get("/api/boards")).json()[0]["update"]["done"] is True
    assert await db.updating_ids() == []


async def test_cut_download_fails(page, device, firmware, test_db, monkeypatch):
    monkeypatch.setattr(updates, "CHUNK", 100)
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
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
    assert (await page.post(UPDATE)).status_code == 204
    app = (await report(device, token, firmware=OLD, assets=OLD_ASSETS)).json()["commands"]["update"]["app"]
    await device.get(app)
    await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=100000)  # no reboot after the download
    assert updates._updates[DEVICE].error == "download_failed"


async def test_old_version_after_the_reboot_is_rolled_back(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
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
    updates.restore(await db.updating_ids())
    assert (await page.get("/api/boards")).json()[0]["update"]["stage"] == "restart"
    r = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5)
    assert "assets" in r.json()["commands"]["update"]
    assert (await report(device, token, firmware=NEW, assets=ASSETS_SHA, uptime=6)).json()["commands"] == {}
    assert (await page.get("/api/boards")).json()[0]["update"] == {
        "available": NEW, "installed": NEW, "outdated": False, "needs_cable": False,
        "stage": None, "progress": None, "error": None, "done": False}
    assert await db.updating_ids() == []


async def test_restart_with_the_old_version_is_interrupted(page, device, firmware, test_db):
    token = await online_board(device, OLD, OLD_ASSETS)
    await flash_app(page, device, token)
    updates._updates.clear()
    updates.restore(await db.updating_ids())
    await report(device, token, firmware=OLD, assets=OLD_ASSETS, uptime=5)
    assert updates._updates[DEVICE].error == "interrupted"
    assert await db.updating_ids() == []


async def test_silent_board_gets_no_answer(page, device, firmware, test_db):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
    updates._updates[DEVICE].active_at -= 901
    assert (await page.get("/api/boards")).json()[0]["update"]["error"] == "no_answer"
    assert await db.updating_ids() == []


async def test_removing_the_board_drops_its_update(page, device, firmware, test_db):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
    await boards.remove(DEVICE)
    assert DEVICE not in updates._updates
    assert not updates._tickets


async def test_database_error_at_the_start_leaves_no_update(firmware, monkeypatch):
    async def broken(*args):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(db, "set_updating", broken)
    with pytest.raises(psycopg.OperationalError):
        await updates.start(DEVICE)
    assert not updates.in_progress(DEVICE)


async def test_assets_wait_for_the_timer(page, device, firmware):
    token = await online_board(device, OLD, OLD_ASSETS, uptime=100)
    await flash_app(page, device, token)
    answer = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=5, timer=60)
    assert "update" not in answer.json()["commands"]
    answer = await report(device, token, firmware=NEW, assets=OLD_ASSETS, uptime=6)
    assert "assets" in answer.json()["commands"]["update"]


async def test_local_firmware_wins_without_a_restart(page, device, firmware, tmp_path):
    await online_board(device, NEW, ASSETS_SHA)
    assert (await page.get("/api/boards")).json()[0]["update"]["outdated"] is False
    local = tmp_path / "local"
    local.mkdir()
    write_bundle(local, version="1.0.0-local.1")
    update = (await page.get("/api/boards")).json()[0]["update"]
    assert (update["available"], update["outdated"]) == ("1.0.0-local.1", True)
    (local / "firmware.json").unlink()
    assert (await page.get("/api/boards")).json()[0]["update"]["available"] == NEW


async def test_running_update_keeps_its_firmware(page, device, firmware, tmp_path):
    await online_board(device, OLD, OLD_ASSETS)
    assert (await page.post(UPDATE)).status_code == 204
    local = tmp_path / "local"
    local.mkdir()
    write_bundle(local, version="1.0.0-local.1")
    assert (await page.get("/api/boards")).json()[0]["update"]["available"] == NEW


# --- the parts, for the install over USB

async def test_firmware_list_is_empty_without_a_bundle(page, tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "FIRMWARE_DIR", tmp_path)
    monkeypatch.setattr(updates, "bundle", None)
    assert (await page.get("/api/firmware")).json() == {"version": None, "parts": []}


async def test_firmware_list_is_sorted_by_address(page, firmware):
    body = (await page.get("/api/firmware")).json()
    assert body["version"] == NEW
    assert [(p["name"], p["address"], p["size"]) for p in body["parts"]] == [
        (name, address, len(data)) for name, (address, data) in sorted(PARTS.items(), key=lambda item: item[1][0])
    ]


async def test_firmware_part_is_the_file(page, firmware):
    assert (await page.get("/api/firmware/bootloader")).content == BOOTLOADER
    assert (await page.get("/api/firmware/app")).content == APP


async def test_firmware_unknown_name_is_not_found(page, firmware):
    assert (await page.get("/api/firmware/nope")).status_code == 404
    assert (await page.get("/api/firmware/..%2Ffirmware.json")).status_code == 404


async def test_firmware_routes_need_a_session(test_db, firmware):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST) as client:
        assert (await client.get("/api/firmware")).status_code == 401
        assert (await client.get("/api/firmware/app")).status_code == 401
