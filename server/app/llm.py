import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import openai

from app.config import LLMConfig
from app.texts import TEXTS

log = logging.getLogger(__name__)

MAX_CALLS = 3

_DAYS = {
    "it": ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
_MONTHS = {
    "it": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
           "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"],
    "en": ["January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"],
}


class LLMError(Exception):
    code = "generic_error"  # key in texts.TEXTS, spoken and shown to the user


class GenericError(LLMError):
    code = "generic_error"


class MissingKey(LLMError):
    code = "missing_key"


class RejectedKey(LLMError):
    code = "rejected_key"


class RateLimited(LLMError):
    code = "rate_limited"


class Unreachable(LLMError):
    code = "unreachable"


@dataclass
class Usage:
    prompt_tokens: int
    completion_tokens: int
    remaining_requests: int | None
    limit_requests: int | None = None


def _now_line(language: str) -> str:
    now = datetime.now(ZoneInfo("Europe/Rome"))
    day, month = _DAYS[language][now.weekday()], _MONTHS[language][now.month - 1]
    if language == "it":
        return f"Adesso è {day} {now.day} {month} {now.year}, ore {now:%H:%M}."
    return f"It is now {day} {now.day} {month} {now.year}, {now:%H:%M}."


def _int_header(headers, name: str) -> int | None:
    value = headers.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


async def _run_one(call_tool: Callable[[str, dict], Awaitable[str]], tool_call) -> str:
    try:
        args = json.loads(tool_call.function.arguments or "{}")
    except json.JSONDecodeError as err:
        return f"Errore: argomenti non validi ({err})"
    if not isinstance(args, dict):
        return "Errore: argomenti non validi (atteso un oggetto JSON)"
    try:
        return await call_tool(tool_call.function.name, args)
    except Exception as err:  # CancelledError is not an Exception, so it still propagates
        log.warning("tool %s failed: %s", tool_call.function.name, type(err).__name__)
        return f"Errore: {err}"


async def run_turn(
    config: LLMConfig,
    history: list[dict],
    user_text: str,
    tools: list[dict],
    call_tool: Callable[[str, dict], Awaitable[str]],
    on_usage: Callable[[Usage], Awaitable[None]],
    language: str,
) -> list[dict]:
    if not config.api_key:
        raise MissingKey()

    texts = TEXTS[language]
    system = {"role": "system", "content": f"{texts['system_prompt']}\n\n{_now_line(language)}"}
    new: list[dict] = [{"role": "user", "content": user_text}]
    try:
        async with openai.AsyncOpenAI(
            base_url=config.base_url, api_key=config.api_key, timeout=10, max_retries=0
        ) as client:
            for call_no in range(1, MAX_CALLS + 1):
                kwargs: dict = {"model": config.model, "messages": [system, *history, *new]}
                if tools:
                    kwargs["tools"] = tools
                    if call_no == MAX_CALLS:
                        kwargs["tool_choice"] = "none"

                raw = await client.chat.completions.with_raw_response.create(**kwargs)
                resp = raw.parse()
                if resp.usage:
                    await on_usage(Usage(
                        resp.usage.prompt_tokens,
                        resp.usage.completion_tokens,
                        _int_header(raw.headers, "x-ratelimit-remaining-requests"),
                        _int_header(raw.headers, "x-ratelimit-limit-requests"),
                    ))

                msg = resp.choices[0].message
                if not msg.tool_calls:
                    content = (msg.content or "").strip()
                    new.append({"role": "assistant", "content": content or texts["fallback"]})
                    return new

                # Only these fields are stored: extra fields (e.g. `reasoning`) make some providers reject the next request.
                new.append({
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                        for tc in msg.tool_calls
                    ],
                })
                results = await asyncio.gather(*(_run_one(call_tool, tc) for tc in msg.tool_calls))
                new.extend(
                    {"role": "tool", "tool_call_id": tc.id, "content": out}
                    for tc, out in zip(msg.tool_calls, results)
                )
    except (openai.AuthenticationError, openai.PermissionDeniedError) as err:
        log.warning("LLM key rejected: %s status=%s", type(err).__name__, err.status_code)
        raise RejectedKey() from err
    except openai.RateLimitError as err:
        log.warning("LLM rate limited: %s status=%s", type(err).__name__, err.status_code)
        raise RateLimited() from err
    except openai.OpenAIError as err:
        log.warning("LLM call failed: %s status=%s", type(err).__name__, getattr(err, "status_code", None))
        raise Unreachable() from err

    # The model kept calling tools even with tool_choice="none"
    new.append({"role": "assistant", "content": texts["fallback"]})
    return new
