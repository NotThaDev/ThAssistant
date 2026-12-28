from datetime import date, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from app import db, weather
from app.config import get_llm_config, key_for, settings
from app.providers import first_day, summarize_usage

GROQ = "https://api.groq.com/openai/v1"
MODEL = "openai/gpt-oss-120b"


async def test_save_settings_writes_and_deletes_in_one_call(test_db):
    await db.save_settings({"language": "it", "llm_model": "m1"})
    await db.save_settings({"language": None, "llm_model": "m2"})
    assert await db.get_settings(["language", "llm_model", "weather_city"]) == {
        "language": None, "llm_model": "m2", "weather_city": None,
    }


async def test_key_is_encrypted_and_read_back(test_db):
    await db.save_settings({"llm_api_key": "sk-abc"})
    async with db._pool.connection() as conn:
        row = await (await conn.execute("SELECT value FROM settings WHERE key = 'llm_api_key'")).fetchone()
    assert "sk-abc" not in row[0]
    assert (await db.get_settings(["llm_api_key"]))["llm_api_key"] == "sk-abc"


async def test_unreadable_key_is_not_replaced_by_env(test_db, monkeypatch):
    await db.save_settings({"llm_api_key": "sk-stored"})
    monkeypatch.setattr(settings, "secret_key", Fernet.generate_key().decode())
    cfg = await get_llm_config()
    assert cfg.key_source == "unreadable"
    assert cfg.api_key is None


async def test_env_url_with_trailing_slash_uses_env_key(test_db, monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "https://env.example/v1/")
    cfg = await get_llm_config()
    assert (cfg.api_key, cfg.key_source) == ("env-key", "env")


async def test_ollama_gets_dummy_key(test_db):
    await db.save_settings({"llm_base_url": "http://host.docker.internal:11434/v1/"})
    cfg = await get_llm_config()
    assert (cfg.api_key, cfg.key_source) == ("ollama", "not_needed")


async def test_key_for_effective_env_and_foreign_urls(test_db):
    await db.save_settings({"llm_base_url": "https://other.example/v1", "llm_api_key": "sk-other"})
    assert await key_for("https://other.example/v1/") == "sk-other"
    assert await key_for("https://env.example/v1") == "env-key"
    assert await key_for("https://foreign.example/v1") is None


def mock_weather(monkeypatch) -> list:
    seen = []
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params)
        return httpx.Response(200, json={
            "current": {"temperature_2m": 10.0, "weather_code": 0},
            "daily": {
                "temperature_2m_max": [12.0],
                "temperature_2m_min": [5.0],
                "precipitation_probability_max": [0],
            },
        })

    monkeypatch.setattr(
        weather.httpx, "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    return seen


async def test_weather_uses_saved_location(test_db, monkeypatch):
    await db.save_settings({"weather_city": "Milano", "weather_lat": "45.46", "weather_lon": "9.19"})
    seen = mock_weather(monkeypatch)
    assert (await weather.saved_forecast())["citta"] == "Milano"
    assert (seen[0]["latitude"], seen[0]["longitude"]) == ("45.46", "9.19")


@pytest.mark.parametrize("saved", [
    {"weather_city": "Milano", "weather_lat": "45.46"},  # lon missing
    {"weather_city": "Milano", "weather_lat": "91", "weather_lon": "9.19"},  # lat out of range
    {"weather_city": "Milano", "weather_lat": "nan", "weather_lon": "9.19"},  # not finite
    {"weather_city": "Milano", "weather_lat": "x", "weather_lon": "9.19"},  # not a number
])
async def test_weather_uses_env_when_saved_location_is_incomplete(test_db, monkeypatch, saved):
    await db.save_settings(saved)
    seen = mock_weather(monkeypatch)
    assert (await weather.saved_forecast())["citta"] == settings.weather_city
    assert seen[0]["latitude"] == str(settings.weather_lat)


def call(call_id: str, name: str = "get_weather") -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": "{}"}}


async def test_turns_page_by_turn_and_keep_tools_together(test_db):
    await db.add_messages("dev1", [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": None, "tool_calls": [call("c1")]},
        {"role": "tool", "content": "sunny", "tool_call_id": "c1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": None, "tool_calls": [call("c2"), call("c3", "other")]},
        {"role": "tool", "content": "rain", "tool_call_id": "c2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "u3"},
        {"role": "assistant", "content": "a3"},
    ])
    page1 = await db.get_turns("dev1", None, 2)
    assert [t["question"] for t in page1] == ["u3", "u2"]
    assert page1[1]["answer"] == "a2"
    assert page1[1]["tools"] == [
        {"name": "get_weather", "arguments": "{}", "result": "rain"},
        {"name": "other", "arguments": "{}", "result": None},  # no result stored
    ]
    page2 = await db.get_turns("dev1", page1[-1]["id"], 1)
    assert [t["question"] for t in page2] == ["u1"]
    assert page2[0]["tools"] == [{"name": "get_weather", "arguments": "{}", "result": "sunny"}]
    assert page2[0]["answer"] == "a1"
    assert await db.get_turns("dev1", page2[-1]["id"], 2) == []


async def test_turns_ignore_other_devices_between_tool_call_and_result(test_db):
    await db.add_messages("dev1", [
        {"role": "user", "content": "d1 q"},
        {"role": "assistant", "content": None, "tool_calls": [call("c1")]},
    ])
    await db.add_messages("dev2", [
        {"role": "user", "content": "d2 q"},
        {"role": "assistant", "content": "d2 a"},
    ])
    await db.add_messages("dev1", [
        {"role": "tool", "content": "sunny", "tool_call_id": "c1"},
        {"role": "assistant", "content": "d1 a"},
    ])
    turns = await db.get_turns("dev1", None, 10)
    assert [(t["question"], t["answer"], t["tools"][0]["result"]) for t in turns] == [("d1 q", "d1 a", "sunny")]
    assert [t["question"] for t in await db.get_turns("dev2", None, 10)] == ["d2 q"]


async def test_devices_newest_first_and_last_answer(test_db):
    assert await db.get_last_answer_at() is None
    await db.add_messages("dev1", [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}])
    await db.add_messages("dev2", [{"role": "user", "content": "q2"}])
    assert [d["id"] for d in await db.get_devices()] == ["dev2", "dev1"]
    assert await db.get_last_answer_at() is not None


async def test_usage_without_rows(test_db):
    data = await db.get_usage(MODEL, GROQ)
    assert data["rows"] == []
    assert data["remaining_requests"] is None
    assert data["limit_requests"] is None
    summary = summarize_usage(data["rows"], data["today"])
    empty = {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0, "cost_partial": False}
    assert summary["today"] == empty
    assert summary["last_30_days"] == empty
    assert [d["date"] for d in summary["days"]] == [
        (data["today"] - timedelta(days=i)).isoformat() for i in range(29, -1, -1)
    ]
    assert summary["days"][-1]["requests"] == 0


async def test_usage_with_unknown_price_has_no_cost(test_db):
    await db.add_usage("some-model", "https://custom.example/v1", 100, 10, None)
    data = await db.get_usage("some-model", "https://custom.example/v1")
    today = summarize_usage(data["rows"], data["today"])["today"]
    assert (today["requests"], today["cost_usd"], today["cost_partial"]) == (1, None, False)


async def test_usage_partial_when_one_model_has_no_price(test_db):
    await db.add_usage(MODEL, GROQ, 1_000_000, 0, None)
    await db.add_usage("some-model", GROQ, 5, 5, None)
    data = await db.get_usage(MODEL, GROQ)
    today = summarize_usage(data["rows"], data["today"])["today"]
    assert today["requests"] == 2
    assert today["cost_usd"] == pytest.approx(0.33)
    assert today["cost_partial"] is True


async def test_usage_rows_include_old_rows_without_base_url(test_db):
    async with db._pool.connection() as conn:
        await conn.execute(
            "INSERT INTO llm_usage (model, prompt_tokens, completion_tokens) VALUES ('old-model', 1, 1)"
        )
    data = await db.get_usage(MODEL, GROQ)
    summary = summarize_usage(data["rows"], data["today"])
    assert summary["today"]["requests"] == 1
    assert summary["today"]["cost_usd"] is None


def test_usage_partial_cost_counts_known_prices_only():
    today = date(2026, 12, 26)
    rows = [
        {"day": today, "model": MODEL, "base_url": GROQ, "requests": 2, "prompt_tokens": 1_000_000, "completion_tokens": 0},
        {"day": today, "model": "some-model", "base_url": GROQ, "requests": 1, "prompt_tokens": 5, "completion_tokens": 5},
    ]
    summary = summarize_usage(rows, today)
    assert summary["today"]["requests"] == 3
    assert summary["today"]["cost_usd"] == pytest.approx(0.33)  # 1M prompt tokens at 0.33 USD per 1M
    assert summary["today"]["cost_partial"] is True


def test_first_day_is_window_or_month_start_whichever_is_earlier():
    assert first_day(date(2026, 12, 1)) == date(2026, 11, 2)
    assert first_day(date(2026, 12, 30)) == date(2026, 12, 1)
    assert first_day(date(2026, 12, 31)) == date(2026, 12, 1)
    assert first_day(date(2027, 3, 1)) == date(2027, 1, 31)
    assert first_day(date(2027, 3, 15)) == date(2027, 2, 14)


def test_this_month_counts_whole_month_beyond_30_days():
    today = date(2026, 12, 31)
    rows = [{"day": date(2026, 12, 1), "model": MODEL, "base_url": GROQ, "requests": 1, "prompt_tokens": 1, "completion_tokens": 1}]
    summary = summarize_usage(rows, today)
    assert summary["this_month"]["requests"] == 1
    assert summary["last_30_days"]["requests"] == 0


def test_this_month_equals_today_on_first_of_month():
    today = date(2027, 3, 1)
    rows = [
        {"day": today, "model": MODEL, "base_url": GROQ, "requests": 1, "prompt_tokens": 1, "completion_tokens": 1},
        {"day": date(2027, 2, 28), "model": MODEL, "base_url": GROQ, "requests": 2, "prompt_tokens": 1, "completion_tokens": 1},
    ]
    summary = summarize_usage(rows, today)
    assert summary["this_month"] == summary["today"]


async def test_remaining_requests_from_latest_row(test_db):
    await db.add_usage(MODEL, GROQ, 1, 1, 50, 100)
    await db.add_usage(MODEL, GROQ, 1, 1, 42, 100)
    data = await db.get_usage(MODEL, GROQ)
    assert data["remaining_requests"] == 42
    assert data["limit_requests"] == 100
    assert data["limits_at"] is not None


async def test_stale_remaining_requests_are_none(test_db):
    async with db._pool.connection() as conn:
        await conn.execute(
            "INSERT INTO llm_usage (model, base_url, prompt_tokens, completion_tokens, remaining_requests, limit_requests, created_at) "
            "VALUES (%s, %s, 1, 1, 42, 100, now() - interval '2 days')",
            (MODEL, GROQ),
        )
    data = await db.get_usage(MODEL, GROQ)
    assert data["remaining_requests"] is None
    assert data["limit_requests"] is None
    assert data["limits_at"] is None


async def test_same_model_on_two_urls_is_not_mixed(test_db):
    await db.add_usage(MODEL, GROQ, 100, 10, 5)
    await db.add_usage(MODEL, "https://other.example/v1", 1000, 100, 9)
    data = await db.get_usage(MODEL, GROQ)
    assert sorted((r["base_url"], r["requests"], r["prompt_tokens"]) for r in data["rows"]) == [
        (GROQ, 1, 100), ("https://other.example/v1", 1, 1000),
    ]
    assert data["remaining_requests"] == 5  # only the given URL's row
