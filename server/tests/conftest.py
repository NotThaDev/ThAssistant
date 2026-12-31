import secrets

import psycopg
import pytest_asyncio
from cryptography.fernet import Fernet

from app import db
from app.config import settings


@pytest_asyncio.fixture
async def test_db(monkeypatch):
    # Own schema per test: real data in the database is never touched.
    base_url = settings.database_url
    schema = "test_" + secrets.token_hex(6)
    async with await psycopg.AsyncConnection.connect(base_url, autocommit=True) as conn:
        await conn.execute(f"CREATE SCHEMA {schema}")

    sep = "&" if "?" in base_url else "?"
    monkeypatch.setattr(settings, "database_url", f"{base_url}{sep}options=-csearch_path%3D{schema}")
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "llm_base_url", "https://env.example/v1")
    monkeypatch.setattr(settings, "llm_api_key", "env-key")
    monkeypatch.setattr(settings, "llm_model", "env-model")
    monkeypatch.setattr(settings, "weather_city", "Roma")  # the tests expect it, whatever .env says
    monkeypatch.setattr(settings, "admin_password", "")  # a developer's values never matter
    monkeypatch.setattr(settings, "password_hash", "")

    await db.init_db()
    yield schema
    await db.close_db()

    async with await psycopg.AsyncConnection.connect(base_url, autocommit=True) as conn:
        await conn.execute(f"DROP SCHEMA {schema} CASCADE")
