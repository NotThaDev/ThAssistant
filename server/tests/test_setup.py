import asyncio
from pathlib import Path

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient

from app import auth, config, db
from app.config import settings
from app.serve import app

HOST = "http://localhost:8000"
ORIGIN = {"Origin": HOST}
PASSWORD = "correct horse"


@pytest.fixture
async def client(test_db, monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=HOST) as c:
        yield c


async def choose(c: AsyncClient, password: str = PASSWORD, origin: dict = ORIGIN):
    return await c.post("/api/setup", json={"password": password}, headers=origin)


async def login(c: AsyncClient, password: str = PASSWORD):
    return await c.post("/api/login", json={"password": password}, headers=ORIGIN)


async def test_first_start_asks_for_password_then_logs_in(client):
    assert (await client.get("/api/setup")).json() == {"needed": True}
    r = await choose(client)
    assert r.status_code == 204
    assert "samesite=strict" in r.headers["set-cookie"].lower()
    assert (await client.get("/api/status")).status_code == 200  # the cookie from the setup is a session
    assert (await client.get("/api/setup")).json() == {"needed": False}

    client.cookies.clear()
    assert (await login(client, "wrong password")).status_code == 401
    assert (await login(client)).status_code == 204


async def test_second_choice_is_refused(client):
    assert (await choose(client)).status_code == 204
    r = await choose(client, "another password")
    assert (r.status_code, r.json()) == (409, {"error": "already_set"})


async def test_short_password_is_refused(client):
    r = await choose(client, "1234567")
    assert r.status_code == 422


async def test_setup_only_from_the_local_machine(client):
    # The network port is closed before the password exists: nothing reaches the setup there.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8080") as other:
        r = await other.post("/api/setup", json={"password": PASSWORD}, headers={"Origin": "http://localhost:8080"})
        assert r.status_code == 403
    assert (await client.get("/api/setup")).json() == {"needed": True}


async def test_admin_password_wins_over_saved_hash(client, monkeypatch):
    assert (await choose(client)).status_code == 204
    monkeypatch.setattr(settings, "admin_password", "env password")
    assert (await client.get("/api/setup")).json() == {"needed": False}
    assert (await choose(client, "another password")).status_code == 409
    client.cookies.clear()
    assert (await login(client)).status_code == 401
    assert (await login(client, "env password")).status_code == 204


async def test_plain_password_is_not_stored(client):
    assert (await choose(client)).status_code == 204
    async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
        rows = await (await conn.execute("SELECT value FROM settings")).fetchall()
    assert rows and all(PASSWORD not in value for (value,) in rows)


async def test_hash_survives_restart(client):
    assert (await choose(client)).status_code == 204
    await db.close_db()
    await db.init_db()
    assert (await client.get("/api/setup")).json() == {"needed": False}
    client.cookies.clear()
    assert (await login(client)).status_code == 204


async def test_bad_secret_key_saves_nothing(client, monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "not-a-fernet-key")
    r = await choose(client)
    assert (r.status_code, r.json()) == (503, {"error": "bad_secret_key"})
    assert (await client.get("/api/setup")).json() == {"needed": True}


async def test_two_parallel_choices_one_wins(client):
    first, second = await asyncio.gather(choose(client, "password one"), choose(client, "password two"))
    assert sorted([first.status_code, second.status_code]) == [204, 409]


def test_secret_from_environment(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "from-env")
    monkeypatch.setattr(config, "SECRETS_DIR", Path("/nonexistent"))
    assert config._secret("SECRET_KEY") == "from-env"


def test_secret_from_file_and_empty_environment_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SECRETS_DIR", tmp_path)
    (tmp_path / "secret_key").write_text("from-file\n")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    assert config._secret("SECRET_KEY") == "from-file"
    monkeypatch.setenv("SECRET_KEY", "")
    assert config._secret("SECRET_KEY") == "from-file"


def test_secret_missing_everywhere_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SECRETS_DIR", tmp_path)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    assert config._secret("SECRET_KEY") == ""


def test_database_url_quotes_password(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/word:1")
    assert config._database_url() == "postgresql://tha:p%40ss%2Fword%3A1@db:5432/tha"
