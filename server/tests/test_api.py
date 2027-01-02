import logging
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.routing import APIRoute
from starlette.requests import Request
from httpx import ASGITransport, AsyncClient

from app import api, auth, boards, db
from app.api import public, router
from app.auth import ApiError
from app.config import settings
from app.main import app

HOST = "http://localhost"
ORIGIN = {"Origin": HOST}
PASSWORD = "correct horse"
SECRET = "sk-live-SECRET-0123456789"


@pytest.fixture
async def client(test_db, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    auth._failures.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST) as c:
        yield c


async def login(c: AsyncClient, password: str = PASSWORD) -> httpx.Response:
    return await c.post("/api/login", json={"password": password}, headers=ORIGIN)


def mock_http(monkeypatch, handler) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    real_client = httpx.AsyncClient

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(
        api.httpx, "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(wrapped), **kwargs),
    )
    return seen


async def test_login_sets_strict_cookie_and_status_works(client):
    r = await login(client)
    assert r.status_code == 204
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert "max-age=2592000" in cookie
    assert (await client.get("/api/status")).json()["db"] == "ok"


async def test_wrong_password_and_blocked_after_five(client):
    for _ in range(5):
        r = await login(client, "wrong")
        assert (r.status_code, r.json()) == (401, {"error": "wrong_password"})
    r = await login(client)  # the right password is refused too
    assert (r.status_code, r.json()) == (429, {"error": "too_many_attempts"})


async def test_login_needs_setup_without_password(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", "")
    r = await login(client)
    assert (r.status_code, r.json()) == (409, {"error": "setup_needed"})


async def test_invalid_secret_key_is_a_clear_error(client, monkeypatch):
    await login(client)  # session from the valid key
    monkeypatch.setattr(settings, "secret_key", "not-a-fernet-key")
    r = await login(client)
    assert (r.status_code, r.json()) == (503, {"error": "bad_secret_key"})
    assert (await client.get("/api/status")).status_code == 401  # sessions need the key too


async def test_cookie_rejected_after_password_change_or_tampering(client, monkeypatch):
    await login(client)
    monkeypatch.setattr(settings, "admin_password", "another password")
    assert (await client.get("/api/settings")).status_code == 401
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    assert (await client.get("/api/settings")).status_code == 200
    client.cookies.clear()
    r = await client.get("/api/settings", headers={"Cookie": "tha_session=not-a-token"})
    assert (r.status_code, r.json()) == (401, {"error": "not_authenticated"})


def test_non_ascii_cookie_is_401(monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    request = Request({"type": "http", "headers": [(b"cookie", "tha_session=\u00e9x".encode())]})
    with pytest.raises(ApiError) as err:
        auth.require_session(request)
    assert err.value.code == "not_authenticated"


async def test_every_api_route_but_login_needs_a_session(client):
    checked = 0
    for route in [*public.routes, *router.routes]:
        if not isinstance(route, APIRoute) or route.path in ("/api/login", "/api/setup"):
            continue
        for method in route.methods:
            r = await client.request(method, route.path, json={}, headers=ORIGIN)
            assert (r.status_code, r.json()) == (401, {"error": "not_authenticated"}), (method, route.path)
            checked += 1
    assert checked >= 10


async def test_state_changing_requests_need_same_origin(client):
    for origin in (None, "null", "http://evil.example", "http://localhost:1"):
        headers = {"Origin": origin} if origin else {}
        r = await client.post("/api/login", json={"password": PASSWORD}, headers=headers)
        assert (r.status_code, r.json()) == (403, {"error": "bad_origin"}), origin
    assert (await login(client)).status_code == 204


async def test_unknown_host_is_refused(client):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://evil.example") as other:
        assert (await other.get("/health")).status_code == 400


async def test_security_headers_on_page_and_api_error(client):
    page = await client.get("/")
    assert page.status_code == 200
    assert page.headers["content-security-policy"].startswith("default-src 'self'")
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["referrer-policy"] == "no-referrer"
    r = await client.get("/api/settings")
    assert r.json() == {"error": "not_authenticated"}
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-security-policy"].startswith("default-src 'self'")


async def test_unknown_api_path_gives_json_error(client):
    r = await client.get("/api/nope")
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})


async def test_page_address_gives_the_page_and_missing_files_stay_404(client):
    r = await client.get("/board")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.text == (await client.get("/")).text
    assert (await client.get("/missing.js")).status_code == 404
    r = await client.get("/api/nope")
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})


async def test_422_names_fields_and_never_echoes_values(client):
    await login(client)
    r = await client.put("/api/settings", json={"llm": {"base_url": "ftp://secret-value.example", "model": "m"}},
                         headers=ORIGIN)
    assert (r.status_code, r.json()) == (422, {"error": "invalid_input", "fields": ["llm.base_url"]})
    assert "secret-value" not in r.text
    r = await client.put("/api/settings", json={"language": None}, headers=ORIGIN)
    assert r.json() == {"error": "invalid_input", "fields": ["language"]}


async def test_old_page_speech_language_is_ignored(client):
    await login(client)
    r = await client.put("/api/settings", json={"speech_language": "it"}, headers=ORIGIN)
    assert r.status_code == 200 and "speech_language" not in r.json()


async def test_empty_put_changes_nothing(client):
    await login(client)
    before = (await client.get("/api/settings")).json()
    r = await client.put("/api/settings", json={}, headers=ORIGIN)
    assert r.status_code == 200 and r.json() == before


async def test_base_url_change_deletes_key_but_trailing_slash_keeps_it(client):
    await login(client)
    await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": SECRET}})
    key = (await client.get("/api/settings")).json()["llm"]["key"]
    assert key == {"source": "db", "last4": "6789"}

    await client.put("/api/settings", headers=ORIGIN, json={"llm": {"base_url": "https://other.example/v1/", "model": "m"}})
    assert (await client.get("/api/settings")).json()["llm"]["key"]["source"] == "db"

    await client.put("/api/settings", headers=ORIGIN, json={"llm": {"base_url": "https://foreign.example/v1", "model": "m"}})
    assert (await client.get("/api/settings")).json()["llm"]["key"] == {"source": "none", "last4": None}


async def test_null_api_key_removes_stored_key(client):
    await login(client)
    await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": SECRET}})
    await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": None}})
    assert (await client.get("/api/settings")).json()["llm"]["key"]["source"] == "none"


async def test_unreadable_key_is_reported(client, monkeypatch):
    await login(client)
    await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": SECRET}})
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    await login(client)  # the old session is invalid with the new key
    assert (await client.get("/api/settings")).json()["llm"]["key"] == {"source": "unreadable", "last4": None}


async def test_connection_test_results(client, monkeypatch):
    await login(client)
    responses = {
        "https://ok.example/v1": httpx.Response(200, json={"data": [{"id": "models/m:latest"}]}),
        "https://missing.example/v1": httpx.Response(200, json={"data": [{"id": "other"}]}),
        "https://bad.example/v1": httpx.Response(401),
        "https://generativelanguage.googleapis.com/v1beta/openai": httpx.Response(400),
        "https://redirect.example/v1": httpx.Response(302, headers={"Location": "https://evil.example/v1/models"}),
        "https://broken.example/v1": httpx.Response(200, json={"nope": 1}),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        base = str(request.url).rsplit("/models", 1)[0]
        if base.startswith("https://timeout.example"):
            raise httpx.ReadTimeout("slow", request=request)
        return responses[base]

    seen = mock_http(monkeypatch, handler)
    expected = {
        "https://ok.example/v1": "ok",
        "https://missing.example/v1": "model_not_found",
        "https://bad.example/v1": "key_rejected",
        "https://generativelanguage.googleapis.com/v1beta/openai": "key_rejected",
        "https://redirect.example/v1": "unreachable",
        "https://broken.example/v1": "unreachable",
        "https://timeout.example/v1": "unreachable",
    }
    for base_url, result in expected.items():
        body = {"base_url": base_url, "model": "m", "api_key": "sk-typed-0000000000"}
        r = await client.post("/api/settings/test", json=body, headers=ORIGIN)
        assert r.json() == {"result": result, "key_sent": True}, base_url
    assert len(seen) == len(expected)  # the redirect was not followed


async def test_connection_test_sends_no_key_to_a_foreign_url(client, monkeypatch):
    await login(client)
    await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": SECRET}})
    seen = mock_http(monkeypatch, lambda request: httpx.Response(200, json={"data": []}))
    r = await client.post("/api/settings/test", headers=ORIGIN,
                          json={"base_url": "https://foreign.example/v1", "model": "m"})
    assert r.json() == {"result": "model_not_found", "key_sent": False}
    assert "authorization" not in seen[0].headers
    r = await client.post("/api/settings/test", headers=ORIGIN,
                          json={"base_url": "https://other.example/v1/", "model": "m"})
    assert r.json()["key_sent"] is True
    assert seen[-1].headers["authorization"] == f"Bearer {SECRET}"


async def test_anthropic_gets_version_header_and_limit(client, monkeypatch):
    await login(client)
    seen = mock_http(monkeypatch, lambda request: httpx.Response(200, json={"data": [{"id": "claude-haiku-5-5"}]}))
    r = await client.post("/api/settings/test", headers=ORIGIN, json={
        "base_url": "https://api.anthropic.com/v1/", "model": "claude-haiku-5-5", "api_key": "sk-ant-typed-0000"})
    assert r.json()["result"] == "ok"
    assert seen[0].headers["anthropic-version"] == "2023-06-01"
    assert seen[0].url.params["limit"] == "1000"


async def test_key_never_in_responses_or_logs(client, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    await login(client)
    texts = []
    texts.append((await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": SECRET}})).text)
    mock_http(monkeypatch, lambda request: httpx.Response(401))
    texts.append((await client.post("/api/settings/test", headers=ORIGIN, json={
        "base_url": "https://other.example/v1", "model": "m"})).text)
    texts.append((await client.get("/api/settings")).text)
    texts.append((await client.put("/api/settings", headers=ORIGIN, json={
        "llm": {"base_url": "https://other.example/v1", "model": "m", "api_key": "x" * 3 + " bad"}})).text)
    assert all(SECRET not in t for t in texts)
    assert SECRET not in caplog.text


async def test_models_come_from_the_provider(client, monkeypatch):
    await login(client)
    data = [{"id": "b"}, {"id": "a"}, {"id": "a"}, {"id": 5}, {"id": ""}, {}, None, "x"]
    seen = mock_http(monkeypatch, lambda request: httpx.Response(200, json={"data": data}))

    async def models(**body) -> dict:
        return (await client.post("/api/models", headers=ORIGIN, json=body)).json()

    assert await models(base_url="https://foreign.example/v1") == {"result": "ok", "models": ["a", "b"], "key_sent": False}
    assert "authorization" not in seen[-1].headers
    typed = await models(base_url="https://foreign.example/v1", api_key="typed-key-1")
    assert seen[-1].headers["authorization"] == "Bearer typed-key-1"
    assert typed["key_sent"] and "typed-key-1" not in str(typed)
    assert await models(base_url="ftp://x") == {"error": "invalid_input", "fields": ["base_url"]}

    data[:] = [{"id": "models/gemini-x"}]
    assert (await models(base_url="https://generativelanguage.googleapis.com/v1beta/openai/"))["models"] == ["gemini-x"]


async def test_models_when_the_provider_refuses_or_is_down(client, monkeypatch):
    await login(client)
    answer = {"status": 401}
    mock_http(monkeypatch, lambda request: httpx.Response(answer["status"]))
    for status, result in ((401, "key_rejected"), (500, "unreachable")):
        answer["status"] = status
        r = await client.post("/api/models", headers=ORIGIN, json={"base_url": "https://env.example/v1"})
        assert r.json() == {"result": result, "models": [], "key_sent": True}


async def test_city_search(client, monkeypatch):
    await login(client)
    assert (await client.get("/api/cities?q=a")).json() == {"error": "invalid_input", "fields": ["q"]}
    mock_http(monkeypatch, lambda request: httpx.Response(200, json={"results": [
        {"name": "Milano", "admin1": "Lombardia", "country": "Italia", "latitude": 45.46, "longitude": 9.19}]}))
    assert (await client.get("/api/cities?q=Milano")).json() == [
        {"name": "Milano", "region": "Lombardia", "country": "Italia", "lat": 45.46, "lon": 9.19}]
    mock_http(monkeypatch, lambda request: httpx.Response(500))
    r = await client.get("/api/cities?q=Milano")
    assert (r.status_code, r.json()) == (503, {"error": "city_search_unavailable"})


async def test_history_requires_device_and_pages(client):
    await login(client)
    assert (await client.get("/api/history")).json() == {"error": "invalid_input", "fields": ["device"]}
    await db.add_messages("dev1", [
        {"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "q2"}, {"role": "assistant", "content": "a2"},
    ])
    first = (await client.get("/api/history?device=dev1&limit=1")).json()
    assert [t["question"] for t in first["turns"]] == ["q2"]
    second = (await client.get(f"/api/history?device=dev1&limit=1&before={first['next_before']}")).json()
    assert [t["question"] for t in second["turns"]] == ["q1"]
    assert [d["id"] for d in (await client.get("/api/devices")).json()] == ["dev1"]


async def test_history_returns_answer_source(client):
    await login(client)
    await db.add_messages("dev-src", [{"role": "user", "content": "che ore sono?"}, {"role": "assistant", "content": "10:00"}], source="local")
    await db.add_messages("dev-src", [{"role": "user", "content": "chi sei?"}, {"role": "assistant", "content": "Tha"}], source="ai")
    turns = (await client.get("/api/history?device=dev-src")).json()["turns"]
    assert [(t["answer"], t["source"]) for t in turns] == [("Tha", "ai"), ("10:00", "local")]


async def test_status_with_db_down(client, monkeypatch):
    await login(client)
    async def no_db() -> bool:
        return False

    monkeypatch.setattr(db, "ping", no_db)
    assert (await client.get("/api/status")).json() == {"db": "error", "key_source": None, "last_answer_at": None}


async def test_history_limit_is_clamped(client):
    await login(client)
    for limit in (0, 1000):
        response = await client.get(f"/api/history?device=dev1&limit={limit}")
        assert response.status_code == 200


async def test_boards_pair_list_and_remove(client):
    await login(client)
    assert (await client.get("/api/boards")).json() == []

    ids = {"Device-Id": "aa:bb:cc:dd:ee:ff", "Client-Id": "client-1"}
    async with AsyncClient(transport=ASGITransport(app=boards.device_app), base_url="http://board") as board:
        code = (await board.post("/xiaozhi/ota/", headers=ids)).json()["activation"]["code"]

    for bad in ("12345", "abcdef", "1234567"):
        r = await client.post("/api/boards", json={"code": bad}, headers=ORIGIN)
        assert (r.status_code, r.json()["error"]) == (422, "invalid_input"), bad
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    r = await client.post("/api/boards", json={"code": wrong}, headers=ORIGIN)
    assert (r.status_code, r.json()) == (404, {"error": "unknown_code"})

    r = await client.post("/api/boards", json={"code": code}, headers=ORIGIN)
    assert (r.status_code, r.json()) == (200, {"id": ids["Device-Id"]})
    [listed] = (await client.get("/api/boards")).json()
    assert set(listed) == {"id", "created_at", "last_seen", "live", "update"}  # no client id, no token hash
    assert listed["live"] is None  # not connected
    assert (listed["id"], listed["last_seen"]) == (ids["Device-Id"], None)

    path = "/api/boards/aa%3Abb%3Acc%3Add%3Aee%3Aff"
    assert (await client.delete(path, headers=ORIGIN)).status_code == 204
    r = await client.delete(path, headers=ORIGIN)
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})


async def test_computers_list_rename_default_and_remove(client, monkeypatch):
    await login(client)
    monkeypatch.setattr(api.computers, "certificate", b"")
    assert (await client.get("/api/computers")).json() == {"available": False, "computers": []}
    monkeypatch.setattr(api.computers, "certificate", b"der")

    await db.save_computer("c1", "Studio", "h1")
    await db.save_computer("c2", "Desk", "h2")
    listed = (await client.get("/api/computers")).json()
    assert listed["available"] is True
    assert [(c["id"], c["is_default"], c["online"]) for c in listed["computers"]] == [
        ("c1", True, False),
        ("c2", False, False),
    ]
    assert set(listed["computers"][0]) == {"id", "name", "is_default", "online", "last_seen"}  # no token hash

    r = await client.patch("/api/computers/c2", json={"name": "  Kitchen  "}, headers=ORIGIN)
    assert r.status_code == 204
    r = await client.patch("/api/computers/c2", json={"is_default": True}, headers=ORIGIN)
    assert r.status_code == 204
    names = {c["id"]: (c["name"], c["is_default"]) for c in (await client.get("/api/computers")).json()["computers"]}
    assert names == {"c1": ("Studio", False), "c2": ("Kitchen", True)}

    for bad in ({"name": ""}, {"name": "   "}, {"name": "x" * 33}, {"name": "a/b"}, {"name": 5}, {}, {"is_default": False}, {"other": 1}):
        r = await client.patch("/api/computers/c1", json=bad, headers=ORIGIN)
        assert (r.status_code, r.json()["error"]) == (422, "invalid_input"), bad
    r = await client.patch("/api/computers/c1", json={"name": "a/b"}, headers=ORIGIN)
    assert r.json()["fields"] == ["name"]

    r = await client.patch("/api/computers/c1", json={"name": "kitchen"}, headers=ORIGIN)
    assert (r.status_code, r.json()) == (409, {"error": "name_taken"})
    r = await client.patch("/api/computers/c1", json={"name": "Studio", "is_default": True}, headers=ORIGIN)
    assert r.status_code == 204  # the same name is not taken by itself
    assert (await client.patch("/api/computers/missing", json={"is_default": True}, headers=ORIGIN)).status_code == 404
    assert (await client.patch("/api/computers/missing", json={"name": "Lab"}, headers=ORIGIN)).json() == {"error": "not_found"}

    assert (await client.delete("/api/computers/c1", headers=ORIGIN)).status_code == 204
    r = await client.delete("/api/computers/c1", headers=ORIGIN)
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})
    [left] = (await client.get("/api/computers")).json()["computers"]
    assert (left["id"], left["is_default"]) == ("c2", True)  # the default moves to the one left


GROQ = "https://api.groq.com/openai/v1"
LIMITS = ("remaining_requests", "limit_requests", "limits_at")


async def _llm(base_url: str):
    return SimpleNamespace(model="m", base_url=base_url)


async def test_usage_reports_groq_daily_limit(client, monkeypatch):
    await login(client)
    monkeypatch.setattr(api, "get_llm_config", lambda: _llm(GROQ))
    await db.add_usage("m", GROQ, 1, 1, 42, 100)
    data = (await client.get("/api/usage")).json()
    assert (data["remaining_requests"], data["limit_requests"]) == (42, 100)
    assert data["limits_at"] is not None


async def test_usage_without_limit_header_has_no_limits(client, monkeypatch):
    await login(client)
    monkeypatch.setattr(api, "get_llm_config", lambda: _llm(GROQ))
    await db.add_usage("m", GROQ, 1, 1, 42, None)
    data = (await client.get("/api/usage")).json()
    assert [data[k] for k in LIMITS] == [None, None, None]


async def test_usage_other_url_has_no_limits(client, monkeypatch):
    await login(client)
    other = "https://other.example/v1"
    monkeypatch.setattr(api, "get_llm_config", lambda: _llm(other))
    await db.add_usage("m", other, 1, 1, 42, 100)
    data = (await client.get("/api/usage")).json()
    assert [data[k] for k in LIMITS] == [None, None, None]
