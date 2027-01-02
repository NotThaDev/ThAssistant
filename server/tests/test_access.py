import asyncio
import json
import os
import socket
import ssl
import stat
import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import psycopg
import uvicorn
import websockets
from cryptography import x509
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app import access, api, auth, boards, db, serve
from app.config import settings
from app.serve import app

REAL_CLIENT = httpx.AsyncClient  # tests patch httpx.AsyncClient: keep the real one
PASSWORD = "correct horse"
LOCAL = "http://localhost:8000"
NET = "http://localhost:8080"
DOMAIN = "tha.example.com"
TOKEN = "cf-token-SECRET-0123456789"
DEVICE = "aa:bb:cc:dd:ee:ff"
CLIENT = "client-1"

# Runs as the fake lego: records its arguments and environment, writes a certificate like lego does.
FAKE_LEGO = '''import datetime, json, os, sys
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

args = sys.argv[1:]
Path("@DUMP@").write_text(json.dumps({"args": args, "env": dict(os.environ)}))
if os.path.exists("@FLAG@"):
    print("error: rateLimited: too many certificates")
    sys.exit(1)
path, domain = Path(args[args.index("--path") + 1]), args[args.index("-d") + 1]
key = ec.generate_private_key(ec.SECP256R1())
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(int.from_bytes(os.urandom(8), "big")).not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=90))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain)]), critical=False)
        .sign(key, hashes.SHA256()))
folder = path / "certificates"
folder.mkdir(parents=True, exist_ok=True)
(folder / f"{domain}.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
(folder / f"{domain}.key").write_bytes(key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
'''


@pytest_asyncio.fixture(autouse=True)
async def access_env(test_db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)  # after test_db, which clears it
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setattr(access, "HTTPS_PORT", port)
    monkeypatch.setattr(serve, "HTTPS_PORT", port)  # serve.py has its own copy of the name
    yield port
    await access._stop()  # HTTPS of this test, if any
    access._server = access._serving = access._renewing = None
    for task in list(access._tasks):
        task.cancel()


def local() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=LOCAL)


def net(base: str = NET) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=base)


def auth_headers(https: bool = False, origin: str = LOCAL) -> dict:
    headers = {"Origin": origin, "Cookie": f"{auth.HTTPS_COOKIE if https else auth.COOKIE}="
               f"{auth.new_cookie_value(https)}"}
    if https:
        headers["X-Forwarded-Proto"] = "https"
    return headers


async def wait_tasks() -> None:
    async with asyncio.timeout(20):
        while access._tasks:
            await asyncio.sleep(0.01)


def mock_cloudflare(monkeypatch, handler) -> None:
    monkeypatch.setattr(access.httpx, "AsyncClient",
                        lambda **kwargs: REAL_CLIENT(transport=httpx.MockTransport(handler), **kwargs))


def zones_found(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"result": [{"id": "zone"}]})


def fake_lego(tmp_path: Path, monkeypatch, fail: bool = False) -> Path:
    """A `lego` first on PATH. Returns the file where it dumps its arguments and environment."""
    bin_dir, dump, flag = tmp_path / "bin", tmp_path / "lego.json", tmp_path / "fail"
    bin_dir.mkdir(exist_ok=True)
    if fail:
        flag.touch()
    helper = tmp_path / "fake_lego.py"
    helper.write_text(FAKE_LEGO.replace("@DUMP@", str(dump)).replace("@FLAG@", str(flag)))
    script = bin_dir / "lego"
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{helper}" "$@"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return dump


async def switch_to_cloudflare(monkeypatch, tmp_path, domain: str = DOMAIN, token: str = TOKEN, fail=False):
    """Asks for HTTPS on this computer and waits for lego: returns the response."""
    fake_lego(tmp_path, monkeypatch, fail=fail)
    mock_cloudflare(monkeypatch, zones_found)
    async with local() as c:
        r = await c.put("/api/access", headers=auth_headers(), json={"mode": "cloudflare", "domain": domain,
                                                                      "token": token})
    await wait_tasks()
    return r


async def test_network_port_closed_until_chosen(test_db):
    async with net() as c:
        assert (await c.get("/health")).status_code == 403  # None: closed
    settings.network = False
    async with net() as c:
        assert (await c.get("/health")).status_code == 403
    settings.network = True
    async with net() as c:
        assert (await c.get("/health")).status_code == 200


async def test_network_port_closed_without_password_or_with_short_one(monkeypatch):
    settings.network = True
    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "password_hash", "")
    async with net() as c:
        assert (await c.get("/health")).status_code == 403
    monkeypatch.setattr(settings, "admin_password", "1234567")
    async with net() as c:
        assert (await c.get("/health")).status_code == 403


async def test_closed_port_refuses_local_host_name_and_setup(monkeypatch):
    settings.network = None
    async with net() as c:
        assert (await c.get("/health", headers={"Host": "localhost:8000"})).status_code == 403
    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "password_hash", "")
    async with net() as c:
        r = await c.post("/api/setup", json={"password": PASSWORD}, headers={"Origin": NET})
    assert r.status_code == 403


async def test_ports_check_the_port_not_the_host_name():
    settings.network = True
    async with local() as c:
        assert (await c.get("/health", headers={"Host": "evil.example"})).status_code == 400
    async with net() as c:
        assert (await c.get("/health", headers={"Host": "evil.example"})).status_code == 200
    async with net("http://localhost:9000") as c:
        assert (await c.get("/health")).status_code == 403


async def test_ota_answers_on_network_port_only_when_visible():
    headers = {"Device-Id": DEVICE, "Client-Id": CLIENT, "X-Forwarded-Proto": "https"}
    async with net() as c:
        assert (await c.post("/xiaozhi/ota/", headers=headers)).status_code == 403
    settings.network = True
    async with net() as c:
        code = (await c.post("/xiaozhi/ota/", headers=headers)).json()["activation"]["code"]
        await boards.approve(code)
        url = (await c.post("/xiaozhi/ota/", headers=headers)).json()["websocket"]["url"]
        assert url.startswith("wss://"), url
        plain = (await c.post("/xiaozhi/ota/", headers={"Device-Id": DEVICE, "Client-Id": CLIENT})).json()
        assert plain["websocket"]["url"].startswith("ws://")


async def test_websocket_without_token_refused_on_network_port(monkeypatch):
    settings.network = True
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    monkeypatch.setattr(serve, "NETWORK_PORT", port)
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", ws="websockets", log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        with pytest.raises(websockets.InvalidStatus) as err:
            await websockets.connect(f"ws://127.0.0.1:{port}/xiaozhi/v1/",
                                     additional_headers={"Device-Id": DEVICE, "Client-Id": CLIENT})
        assert err.value.response.status_code == 403
    finally:
        server.should_exit = True
        await task


async def test_closed_network_port_ignores_the_saved_domain_for_redirects():
    settings.access_mode, settings.access_domain = "cloudflare", DOMAIN
    async with net() as c:
        r = await c.get("/board", headers={"Host": "evil.example"}, follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (307, f"https://{DOMAIN}/board")
        r = await c.get("/history?page=2", follow_redirects=False)
        assert r.headers["location"] == f"https://{DOMAIN}/history?page=2"
        r = await c.post("/api/settings", headers={"Origin": NET}, follow_redirects=False)
        assert r.status_code == 403


async def test_https_cookie_is_separate_and_secure():
    settings.network = True
    async with net() as c:
        r = await c.post("/api/login", json={"password": PASSWORD},
                         headers={"Origin": NET, "X-Forwarded-Proto": "https"})
        assert r.status_code == 204
        cookie = r.headers["set-cookie"]
        assert cookie.startswith("__Host-tha_session=") and "secure" in cookie.lower()
        # An HTTP session value under the HTTPS name is refused, and the reverse.
        wrong = {"Cookie": f"{auth.HTTPS_COOKIE}={auth.new_cookie_value(False)}", "X-Forwarded-Proto": "https"}
        assert (await c.get("/api/status", headers=wrong)).status_code == 401
        right = {"Cookie": f"{auth.HTTPS_COOKIE}={auth.new_cookie_value(True)}", "X-Forwarded-Proto": "https"}
        assert (await c.get("/api/status", headers=right)).status_code == 200
        http_cookie = {"Cookie": f"{auth.COOKIE}={auth.new_cookie_value(True)}"}
        assert (await c.get("/api/status", headers=http_cookie)).status_code == 401


async def test_wrong_passwords_on_network_do_not_block_this_computer():
    settings.network = True
    async with net() as c:
        for _ in range(5):
            r = await c.post("/api/login", json={"password": "wrong password"}, headers={"Origin": NET})
            assert r.status_code == 401
        r = await c.post("/api/login", json={"password": PASSWORD}, headers={"Origin": NET})
        assert r.status_code == 429  # also with the right password
    async with local() as c:
        assert (await c.post("/api/login", json={"password": PASSWORD}, headers={"Origin": LOCAL})).status_code == 204


async def test_put_cloudflare_refused_on_network_port_even_with_forwarded_proto():
    settings.network = True
    async with net() as c:
        for headers in ({**auth_headers(origin=NET)}, {**auth_headers(https=True, origin=NET)}):
            r = await c.put("/api/access", headers=headers, json={"mode": "cloudflare", "domain": DOMAIN,
                                                                  "token": TOKEN})
            assert (r.status_code, r.json()) == (403, {"error": "not_encrypted"})
    assert access.state["state"] == "idle"


@pytest.mark.parametrize("domain", ["nodot", "bad_name.example.com", "-x.example.com", "a..example.com", "a" * 300])
async def test_bad_domains_are_refused(domain):
    async with local() as c:
        r = await c.put("/api/access", headers=auth_headers(), json={"mode": "cloudflare", "domain": domain,
                                                                      "token": TOKEN})
    assert r.status_code == 422
    assert TOKEN not in r.text


async def test_cloudflare_answers_are_reported(monkeypatch):
    cases = {
        "token_rejected": httpx.Response(403),
        "domain_not_found": httpx.Response(200, json={"result": []}),
    }
    for code, response in cases.items():
        mock_cloudflare(monkeypatch, lambda request, response=response: response)
        async with local() as c:
            r = await c.put("/api/access", headers=auth_headers(), json={"mode": "cloudflare", "domain": DOMAIN,
                                                                          "token": TOKEN})
        assert (r.status_code, r.json()) == (422, {"error": code}), code
        assert access.state == {"state": "idle", "error": None}
        assert settings.access_mode == "local"

    def unreachable(request):
        raise httpx.ConnectError("no route", request=request)

    mock_cloudflare(monkeypatch, unreachable)
    async with local() as c:
        r = await c.put("/api/access", headers=auth_headers(), json={"mode": "cloudflare", "domain": DOMAIN,
                                                                      "token": TOKEN})
    assert (r.status_code, r.json()) == (502, {"error": "cloudflare_unreachable"})
    assert settings.access_mode == "local" and access.state["state"] == "idle"


async def test_lego_success_switches_on_and_keeps_the_token_out_of_its_arguments(monkeypatch, tmp_path, test_db):
    await switch_to_cloudflare(monkeypatch, tmp_path)
    assert settings.access_mode == "cloudflare" and settings.access_domain == DOMAIN
    assert access.state == {"state": "idle", "error": None}
    seen = json.loads((tmp_path / "lego.json").read_text())
    assert TOKEN not in " ".join(seen["args"])
    assert seen["env"]["CF_DNS_API_TOKEN"] == TOKEN
    assert "SECRET_KEY" not in seen["env"] and settings.secret_key not in seen["env"].values()
    assert await db.get_setting("cloudflare_token") == TOKEN
    async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
        raw = await (await conn.execute("SELECT value FROM settings WHERE key = 'cloudflare_token'")).fetchone()
    assert TOKEN not in raw[0]


async def test_lego_failure_leaves_this_computer(monkeypatch, tmp_path, test_db):
    await switch_to_cloudflare(monkeypatch, tmp_path, fail=True)
    assert settings.access_mode == "local"
    assert access.state == {"state": "setup_failed", "error": "rate_limited"}  # the fake lego says rateLimited
    assert await db.get_setting("cloudflare_token") is None


async def test_failed_renewal_waits_also_after_a_restart(monkeypatch, test_db):
    settings.certs_dir.mkdir(parents=True, exist_ok=True)
    settings.access_mode, settings.access_domain = "cloudflare", DOMAIN
    await db.save_settings({"cloudflare_token": TOKEN})
    calls = []

    async def lego(domain, token):
        calls.append(domain)
        return "certificate_failed"

    monkeypatch.setattr(access, "_lego", lego)
    await access._renew()
    await access._renew()
    assert calls == [DOMAIN]
    assert access.state == {"state": "failed", "error": "certificate_failed"}


async def test_failed_new_domain_is_not_a_failed_renewal(monkeypatch, tmp_path, test_db):
    await switch_to_cloudflare(monkeypatch, tmp_path, fail=True)
    assert access.state["state"] == "setup_failed"
    assert not (settings.certs_dir / "last_failure").exists()


async def test_token_never_in_answers(monkeypatch, tmp_path, test_db):
    r = await switch_to_cloudflare(monkeypatch, tmp_path)
    assert TOKEN not in r.text
    async with local() as c:
        got = await c.get("/api/access", headers=auth_headers())
    assert got.status_code == 200 and TOKEN not in got.text
    assert got.json()["has_token"] is True and got.json()["url"] == f"https://{DOMAIN}"


async def test_https_answers_then_renews_then_stops(monkeypatch, tmp_path, test_db, access_env):
    port = access_env
    await switch_to_cloudflare(monkeypatch, tmp_path)
    async with REAL_CLIENT(base_url=f"https://127.0.0.1:{port}", verify=False) as c:
        assert (await c.get("/health")).status_code == 200
    # The renewal writes a new certificate: the server gives it out without a restart.
    fake_lego(tmp_path, monkeypatch)
    await access._renew()
    served = await asyncio.to_thread(ssl.get_server_certificate, ("127.0.0.1", port))
    on_disk = x509.load_pem_x509_certificate((settings.certs_dir / "certificates" / f"{DOMAIN}.crt").read_bytes())
    assert x509.load_pem_x509_certificate(served.encode()).serial_number == on_disk.serial_number

    async with local() as c:
        r = await c.put("/api/access", headers=auth_headers(), json={"mode": "local", "network": False})
    assert r.status_code == 202
    await wait_tasks()
    assert settings.access_mode == "local" and await db.get_setting("cloudflare_token") is None
    assert not (settings.certs_dir / "certificates").exists()
    with pytest.raises(httpx.ConnectError):
        async with REAL_CLIENT(base_url=f"https://127.0.0.1:{port}", verify=False) as c:
            await c.get("/health")


async def test_status_stream_ends_when_the_switch_goes_off(test_db):
    settings.network = True
    request_scope = {"type": "http", "method": "GET", "path": "/api/status/stream", "scheme": "http",
                     "server": ("localhost", 8080), "access": "network",
                     "headers": [(b"cookie", f"tha_session={auth.new_cookie_value(False)}".encode())]}
    stream = api.status_stream(Request(request_scope))
    assert (await stream.__anext__())["status"]["db"] == "ok"
    settings.network = False
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(stream.__anext__(), 5)


async def test_setup_with_network_off_stays_closed(monkeypatch, test_db):
    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "password_hash", "")
    async with local() as c:
        r = await c.post("/api/setup", json={"password": PASSWORD, "network": False}, headers={"Origin": LOCAL})
        assert r.status_code == 204
    assert settings.network is False
    async with net() as c:
        assert (await c.get("/health")).status_code == 403


async def test_setup_opens_the_network_by_default(monkeypatch, test_db):
    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "password_hash", "")
    async with local() as c:
        assert (await c.post("/api/setup", json={"password": PASSWORD}, headers={"Origin": LOCAL})).status_code == 204
    assert settings.network is True
    async with net() as c:
        assert (await c.get("/health")).status_code == 200
