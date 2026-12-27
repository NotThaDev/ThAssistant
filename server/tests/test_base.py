from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

from app import db
from app.config import get_language, get_llm_config, get_speech_language, settings
from app.main import app


async def test_db_value_beats_env(test_db):
    await db.set_setting("llm_model", "db-model")
    await db.set_setting("llm_base_url", "https://env.example/v1")
    cfg = await get_llm_config()
    assert cfg.model == "db-model"
    assert cfg.base_url == "https://env.example/v1"


async def test_falls_back_to_env(test_db):
    cfg = await get_llm_config()
    assert cfg.model == "env-model"
    assert cfg.base_url == "https://env.example/v1"
    assert cfg.api_key == "env-key"


async def test_env_key_not_sent_to_other_provider(test_db):
    await db.set_setting("llm_base_url", "https://other.example/v1")
    cfg = await get_llm_config()
    assert cfg.base_url == "https://other.example/v1"
    assert cfg.api_key is None


async def test_api_key_not_plaintext_in_db(test_db):
    await db.set_setting("llm_api_key", "sk-secret-123")
    async with db._pool.connection() as conn:
        row = await (await conn.execute("SELECT value FROM settings WHERE key = 'llm_api_key'")).fetchone()
    assert "sk-secret-123" not in row[0]
    assert await db.get_setting("llm_api_key") == "sk-secret-123"


async def test_wrong_secret_key_returns_empty(test_db, monkeypatch):
    await db.set_setting("llm_api_key", "sk-secret-123")
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    assert await db.get_setting("llm_api_key") == ""


async def test_history_round_trip(test_db):
    tool_call = {"id": "c1", "type": "function", "function": {"name": "get_weather", "arguments": "{}"}}
    messages = [
        {"role": "user", "content": "che tempo fa?"},
        {"role": "assistant", "content": None, "tool_calls": [tool_call]},
        {"role": "tool", "content": "sunny", "tool_call_id": "c1"},
        {"role": "assistant", "content": "Sole."},
    ]
    await db.add_messages("dev1", messages)
    assert await db.get_history("dev1") == messages
    assert await db.get_history("other-device") == []


async def test_turn_source_is_saved_but_not_sent_to_model(test_db):
    await db.add_messages("dev1", [{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"}])
    await db.add_messages("dev1", [{"role": "user", "content": "q2"}, {"role": "assistant", "content": "a2"}], source="ai")
    await db.add_messages("dev1", [{"role": "user", "content": "q3"}, {"role": "assistant", "content": "a3"}], source="local")
    turns = await db.get_turns("dev1", None, 10)
    assert [(t["question"], t["source"]) for t in turns] == [("q3", "local"), ("q2", "ai"), ("q1", None)]
    assert all("source" not in m for m in await db.get_history("dev1"))


async def test_history_window_trimmed_to_user(test_db):
    tool_call = {"id": "c1", "type": "function", "function": {"name": "get_weather", "arguments": "{}"}}
    await db.add_messages(
        "dev1",
        [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": None, "tool_calls": [tool_call]},
            {"role": "tool", "content": "sunny", "tool_call_id": "c1"},
            {"role": "assistant", "content": "a"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a2"},
        ],
    )
    # limit=4 starts at the tool result: it must be dropped
    history = await db.get_history("dev1", limit=4)
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "u2"


async def test_health_ok(test_db):
    await db.set_setting("llm_api_key", "sk-x")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        r = await client.get("/health")
    assert r.json() == {"db": "ok", "llm": "ok"}


async def test_health_missing_key(test_db, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        r = await client.get("/health")
    assert r.json() == {"db": "ok", "llm": "missing_key"}


async def test_language_defaults_to_english(test_db):
    assert await get_language() == "en"


async def test_language_setting_is_used_when_valid(test_db):
    await db.set_setting("language", "it")
    assert await get_language() == "it"


async def test_unknown_language_falls_back_to_english(test_db):
    await db.set_setting("language", "fr")
    assert await get_language() == "en"


async def test_speech_language_is_auto_unless_a_known_one_is_saved(test_db):
    assert await get_speech_language() == "auto"
    for saved, used in (("it", "it"), ("en", "en"), ("fr", "auto")):
        await db.set_setting("speech_language", saved)
        assert await get_speech_language() == used


async def test_database_failure_falls_back_to_english(monkeypatch):
    async def broken(key):
        raise ConnectionError("db down")

    monkeypatch.setattr(db, "get_setting", broken)
    assert await get_language() == "en"
    assert await get_speech_language() == "auto"
