import asyncio
import hashlib
import json

import httpx
import psycopg
import pytest
from httpx import ASGITransport, AsyncClient

from app import db, firmware, live, updates
from app.config import settings
from app.serve import app
from test_live import DEVICE, HOST, device, page  # noqa: F401 (fixtures)
from test_updates import APP, BODY, LOCAL, NEW, OLD, OLD_ASSETS, PARTS, UPDATE, add_local_build, online_board, post_update, write_bundle

IDLE = {"state": "idle", "percent": 0, "version": None, "error": None}


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    def clear():
        firmware._latest = None
        updates._updates.clear()
        updates._tickets.clear()
        live._devices.clear()

    clear()
    monkeypatch.setattr(live, "HOLD_SECONDS", 0.1)
    yield
    clear()


@pytest.fixture
def roots(tmp_path, monkeypatch):
    """tmp/local is the built one, tmp/models/firmware the GitHub downloads."""
    monkeypatch.setattr(firmware, "FIRMWARE_DIR", tmp_path)
    monkeypatch.setattr(settings, "models_dir", str(tmp_path / "models"))
    return tmp_path


def github_root(roots):
    return roots / "models" / "firmware"


def mock_net(monkeypatch, handler) -> None:
    """Every httpx client of the firmware module talks to the handler, never to the network."""
    real = httpx.AsyncClient
    monkeypatch.setattr(firmware.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))


def net(releases=(), status=200, files=None, builder=None, calls=None):
    """Fake GitHub (API, download and CDN) and builder. `files` are served from the release download and the CDN."""
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        name = request.url.path.rsplit("/", 1)[-1]
        if request.url.host == "builder":
            return httpx.Response(202 if request.method == "POST" else 200, json=builder)
        if request.url.host == "api.github.com":
            return httpx.Response(status, json=list(releases)) if status == 200 else httpx.Response(status)
        if request.url.host == "github.com" and name == "firmware.json":
            return httpx.Response(302, headers={"location": f"https://cdn.example{request.url.path}"})
        if name in (files or {}):
            return httpx.Response(200, content=files[name])
        return httpx.Response(404)

    return handler


def published(manifest_version=NEW) -> dict[str, bytes]:
    """The release files of NEW, as GitHub serves them: the part files and the manifest."""
    manifest = {"version": manifest_version}
    for name, (address, data) in PARTS.items():
        manifest[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "address": address}
    files = {f"{name}.bin": data for name, (_, data) in PARTS.items()}
    files["firmware.json"] = json.dumps(manifest).encode()
    return files


def tag(version: str, **flags) -> dict:
    return {"tag_name": f"firmware-v{version}", "draft": False, "prerelease": False, **flags}


# --- where a firmware is found

def test_find_takes_only_a_valid_version_and_a_complete_folder(roots):
    write_bundle(roots / "local" / NEW)
    assert firmware.find("local", NEW).app.size == len(APP)
    for source, version in [("local", "../x"), ("local", "1.0.0/.."), ("local", "/etc"), ("local", "1.0"),
                            ("github", LOCAL), ("cloud", NEW)]:
        assert firmware.find(source, version) is None


def test_find_refuses_a_file_of_another_size_or_a_missing_one(roots):
    folder = roots / "local" / NEW
    write_bundle(folder)
    (folder / "app.bin").write_bytes(b"short")
    assert firmware.find("local", NEW) is None
    write_bundle(folder)
    (folder / "assets.bin").unlink()
    assert firmware.find("local", NEW) is None


def test_find_refuses_a_manifest_of_another_version(roots):
    write_bundle(roots / "local" / NEW, version="1.0.1")
    assert firmware.find("local", NEW) is None


def test_local_version_is_the_latest_file_if_it_is_complete(roots):
    write_bundle(roots / "local" / LOCAL, version=LOCAL)
    assert firmware.local_version() is None  # no latest file yet
    add_local_build(roots, LOCAL)
    assert firmware.local_version() == LOCAL
    (roots / "local" / LOCAL / "app.bin").unlink()
    assert firmware.local_version() is None


# --- the latest release on GitHub

async def test_latest_is_the_greatest_published_release(monkeypatch, roots):
    releases = [tag("1.9.0"), tag("1.10.0"), tag("1.11.0", draft=True), tag("1.12.0", prerelease=True),
                tag("1.12.1-rc.1"), {"tag_name": "app-v2.0.0", "draft": False, "prerelease": False}]
    mock_net(monkeypatch, net(releases=releases))
    assert await firmware.github_latest() == ("ok", "1.10.0")


async def test_no_release_is_none(monkeypatch, roots):
    mock_net(monkeypatch, net(releases=[{"tag_name": "app-v1.0.0", "draft": False, "prerelease": False}]))
    assert await firmware.github_latest() == ("none", None)


async def test_github_refusal_is_unreachable_with_the_newest_download_and_is_cached(monkeypatch, roots):
    write_bundle(github_root(roots) / "1.8.0", version="1.8.0")
    write_bundle(github_root(roots) / "1.9.0", version="1.9.0")
    calls = []
    mock_net(monkeypatch, net(status=403, calls=calls))
    assert await firmware.github_latest() == ("unreachable", "1.9.0")
    assert await firmware.github_latest() == ("unreachable", "1.9.0")
    assert len(calls) == 1


async def test_pages_asking_together_ask_github_once(monkeypatch, roots):
    calls = []
    mock_net(monkeypatch, net(releases=[tag("1.9.0")], calls=calls))
    answers = await asyncio.gather(*(firmware.github_latest() for _ in range(3)))
    assert answers == [("ok", "1.9.0")] * 3
    assert len(calls) == 1


# --- the download from GitHub

async def test_download_follows_the_redirect_and_keeps_the_bundle(monkeypatch, roots):
    calls = []
    mock_net(monkeypatch, net(files=published(), calls=calls))
    bundle = await firmware.download(NEW)
    assert (bundle.source, bundle.version) == ("github", NEW)
    assert bundle.app.path.read_bytes() == APP
    assert any(url.startswith("https://cdn.example/") for url in calls)
    requests = len(calls)
    assert (await firmware.download(NEW)).version == NEW  # kept: no second download
    assert len(calls) == requests


async def test_download_with_a_wrong_sha_leaves_nothing_behind(monkeypatch, roots):
    files = published()
    files["app.bin"] = b"x" * len(APP)
    mock_net(monkeypatch, net(files=files))
    assert await firmware.download(NEW) is None
    assert list(github_root(roots).iterdir()) == []


async def test_download_too_large_or_of_another_version_is_refused(monkeypatch, roots):
    mock_net(monkeypatch, net(files=published()))
    monkeypatch.setattr(firmware, "FILE_MAX", 10)
    assert await firmware.download(NEW) is None
    monkeypatch.setattr(firmware, "FILE_MAX", 16 * 1024 * 1024)
    monkeypatch.setattr(firmware, "MANIFEST_MAX", 10)
    assert await firmware.download(NEW) is None
    monkeypatch.setattr(firmware, "MANIFEST_MAX", 64 * 1024)
    mock_net(monkeypatch, net(files=published(manifest_version="1.0.1")))
    assert await firmware.download(NEW) is None
    assert list(github_root(roots).iterdir()) == []


async def test_download_of_an_invalid_version_is_not_asked(monkeypatch, roots):
    calls = []
    mock_net(monkeypatch, net(files=published(), calls=calls))
    assert await firmware.download("../x") is None
    assert calls == []


async def test_download_removes_older_versions_unless_in_use(monkeypatch, roots):
    write_bundle(github_root(roots) / "0.9.0", version="0.9.0")
    write_bundle(github_root(roots) / "0.8.0", version="0.8.0")
    mock_net(monkeypatch, net(files=published()))
    assert await firmware.download(NEW, in_use={"0.8.0"})
    assert sorted(folder.name for folder in github_root(roots).iterdir()) == ["0.8.0", NEW]


# --- the builder

async def test_builder_states_and_start(monkeypatch, roots):
    building = {"state": "building", "percent": 42, "version": None, "error": None}
    mock_net(monkeypatch, net(builder=building))
    assert await firmware.builder_state() == building
    assert await firmware.start_build() == building


async def test_builder_off_or_of_another_shape(monkeypatch, roots):
    monkeypatch.setattr(firmware, "BUILDER_URL", "http://127.0.0.1:1")
    assert await firmware.builder_state() == IDLE | {"state": "off"}
    assert await firmware.start_build() is None
    monkeypatch.setattr(firmware, "BUILDER_URL", "http://builder:8080")
    mock_net(monkeypatch, net(builder={"state": "dancing"}))
    assert await firmware.builder_state() == IDLE | {"state": "off"}


# --- the routes

async def test_firmware_state_lists_both_sources(page, roots, monkeypatch):
    add_local_build(roots, LOCAL)
    mock_net(monkeypatch, net(releases=[tag("1.9.0")], builder=IDLE))
    assert (await page.get("/api/firmware")).json() == {
        "github": {"state": "ok", "version": "1.9.0"},
        "local": {"state": "idle", "percent": 0, "version": LOCAL, "error": None}}


async def test_build_starts_the_builder(page, monkeypatch):
    mock_net(monkeypatch, net(builder={"state": "building", "percent": 0, "version": None, "error": None}))
    r = await page.post("/api/firmware/build")
    assert (r.status_code, r.json()["state"]) == (202, "building")


async def test_build_with_the_builder_off_is_503(page, monkeypatch):
    monkeypatch.setattr(firmware, "BUILDER_URL", "http://127.0.0.1:1")
    r = await page.post("/api/firmware/build")
    assert (r.status_code, r.json()) == (503, {"error": "builder_off"})


async def test_local_parts_and_files(page, roots):
    add_local_build(roots, NEW)
    body = (await page.get(f"/api/firmware/local/{NEW}")).json()
    assert body["version"] == NEW
    assert [(p["name"], p["address"], p["size"]) for p in body["parts"]] == [
        (name, address, len(data)) for name, (address, data) in sorted(PARTS.items(), key=lambda item: item[1][0])]
    assert (await page.get(f"/api/firmware/local/{NEW}/app")).content == APP


async def test_unknown_firmware_is_not_found(page, roots):
    assert (await page.get("/api/firmware/local/9.9.9")).status_code == 404
    assert (await page.get(f"/api/firmware/local/{NEW}/nope")).status_code == 404
    assert (await page.get(f"/api/firmware/local/{NEW}/..%2Ffirmware.json")).status_code == 404


async def test_invalid_source_or_version_is_refused(page):
    assert (await page.get("/api/firmware/cloud/1.0.0")).status_code == 422
    assert (await page.get("/api/firmware/local/1.0")).status_code == 422
    assert (await page.get("/api/firmware/local/1.0.0-x")).status_code == 422


async def test_github_parts_are_downloaded_when_missing(page, roots, monkeypatch):
    mock_net(monkeypatch, net(files=published()))
    assert (await page.get(f"/api/firmware/github/{NEW}")).json()["version"] == NEW
    assert (await page.get(f"/api/firmware/github/{NEW}/app")).content == APP


async def test_github_unavailable_is_503(page, roots, monkeypatch):
    mock_net(monkeypatch, net(files={}))
    r = await page.get(f"/api/firmware/github/{NEW}")
    assert (r.status_code, r.json()) == (503, {"error": "github_unavailable"})


async def test_file_route_never_downloads(page, roots, monkeypatch):
    calls = []
    mock_net(monkeypatch, net(files=published(), calls=calls))
    assert (await page.get(f"/api/firmware/github/{NEW}/app")).status_code == 404
    assert calls == []


async def test_update_from_github_downloads_first(page, device, roots, monkeypatch):
    await online_board(device, OLD, OLD_ASSETS)
    mock_net(monkeypatch, net(files=published()))
    assert (await post_update(page, {"source": "github", "version": NEW})).status_code == 204
    assert updates._updates[DEVICE].bundle.source == "github"


async def test_update_from_github_unavailable_fails_the_update(page, device, roots, monkeypatch):
    await online_board(device, OLD, OLD_ASSETS)
    mock_net(monkeypatch, net(files={}))
    assert (await post_update(page, {"source": "github", "version": NEW})).status_code == 204
    assert (await page.get("/api/boards")).json()[0]["update"]["error"] == "github_unavailable"
    assert not updates.in_progress(DEVICE)


async def test_firmware_routes_need_a_session(test_db, roots):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST, headers={"Origin": HOST}) as client:
        assert (await client.get("/api/firmware")).status_code == 401
        assert (await client.post("/api/firmware/build")).status_code == 401
        assert (await client.get(f"/api/firmware/local/{NEW}")).status_code == 401
        assert (await client.get(f"/api/firmware/local/{NEW}/app")).status_code == 401
        assert (await client.post(UPDATE, json=BODY)).status_code == 401


# --- the database

async def test_old_database_with_the_boolean_is_migrated(test_db):
    await db.close_db()
    async with await psycopg.AsyncConnection.connect(settings.database_url, autocommit=True) as conn:
        await conn.execute("ALTER TABLE boards DROP COLUMN update_target")
        await conn.execute("ALTER TABLE boards ADD COLUMN updating boolean NOT NULL DEFAULT false")
        await conn.execute("INSERT INTO boards (device_id, client_id, updating) VALUES ('old', 'c', true)")
    await db.init_db()
    async with await psycopg.AsyncConnection.connect(settings.database_url, autocommit=True) as conn:
        columns = {row[0] for row in await (await conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'boards'")).fetchall()}
    assert "updating" not in columns and "update_target" in columns
    assert await db.updating_ids() == []
