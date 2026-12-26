import asyncio
import logging
import time

import psycopg

from app import db, llm, tts, weather
from app.config import get_language, get_llm_config
from app.providers import normalize_url

log = logging.getLogger(__name__)

PING_TOOL = {
    "type": "function",
    "function": {"name": "ping", "description": "Harmless test tool. Call it when asked.", "parameters": {"type": "object", "properties": {}}},
}
VOICE_SENTENCES = {"en": "This is a voice test.", "it": "Questa è una prova vocale."}

_running = False


async def _db() -> tuple[str, str | None]:
    return ("ok", None) if await db.ping() else ("failed", "db_unavailable")


async def _llm() -> tuple[str, str | None]:
    if not await db.ping():
        return "failed", "db_unavailable"
    config = await get_llm_config()
    language = await get_language()
    called = False

    async def call_tool(name: str, args: dict) -> str:
        nonlocal called
        called = name == "ping"
        return "pong"

    async def on_usage(usage: llm.Usage) -> None:
        try:
            await db.add_usage(config.model, normalize_url(config.base_url), usage.prompt_tokens,
                               usage.completion_tokens, usage.remaining_requests)
        except psycopg.Error as e:  # usage is a side note: it never fails the check
            log.warning("cannot record self-test usage: %s", type(e).__name__)

    try:
        # Empty history: nothing is written to messages.
        await llm.run_turn(config, [], "Call the ping tool once, then reply OK.", [PING_TOOL],
                           call_tool, on_usage, language)
    except llm.LLMError as e:
        return "failed", e.code
    return ("ok", None) if called else ("warning", "tool_not_called")


async def _weather() -> tuple[str, str | None]:
    return ("failed", "weather_unavailable") if (await weather.get_weather()).startswith("Errore") else ("ok", None)


async def _voice() -> tuple[str, str | None]:
    language = await get_language()
    audio = await tts.synthesize(VOICE_SENTENCES[language], language)
    return ("ok", None) if len(audio) else ("failed", "empty_audio")


async def _run(check_id: str, check, timeout: int) -> dict:
    started = time.monotonic()
    try:
        status, detail = await asyncio.wait_for(check(), timeout)
    except TimeoutError:
        status, detail = "failed", "timeout"
    except psycopg.Error as e:
        log.warning("self-test %s: database error %s", check_id, type(e).__name__)
        status, detail = "failed", "db_unavailable"
    except Exception as e:
        log.warning("self-test %s failed: %s", check_id, type(e).__name__)
        status, detail = "failed", "generic_error"
    return {"id": check_id, "status": status, "detail": detail,
            "ms": round((time.monotonic() - started) * 1000)}


async def run_all() -> dict | None:
    """Returns None when another run is in progress."""
    global _running
    if _running:
        return None
    _running = True
    try:
        checks = await asyncio.gather(
            _run("db", _db, 6), _run("llm", _llm, 60), _run("weather", _weather, 10), _run("voice", _voice, 60),
        )
        return {"checks": checks}
    finally:
        _running = False
