import asyncio
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import llm
from app.config import LLMConfig
from app.llm import (
    MissingKey,
    RateLimited,
    RejectedKey,
    Unreachable,
    Usage,
    run_turn,
)
from app.texts import TEXTS


class FakeOpenAI:
    """Local OpenAI-compatible endpoint. `queue` holds scripted responses, `default` is used when it is empty."""

    def __init__(self):
        self.queue: list[tuple[int, dict, dict]] = []
        self.default: tuple[int, dict, dict] = (500, {"error": {"message": "boom"}}, {})
        self.bodies: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                fake.bodies.append(json.loads(self.rfile.read(length)))
                status, body, headers = fake.queue.pop(0) if fake.queue else fake.default
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake():
    server = FakeOpenAI()
    yield server
    server.close()


def completion(content=None, tool_calls=(), extra=None, usage=(10, 5)):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = [
            {"id": tid, "type": "function", "function": {"name": name, "arguments": args}}
            for tid, name, args in tool_calls
        ]
    msg.update(extra or {})
    return {
        "id": "x", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": sum(usage)},
    }


def ok(body, headers=None):
    return (200, body, headers or {})


def config(base_url, api_key="test-key"):
    return LLMConfig(base_url=base_url, api_key=api_key, model="test-model")


async def no_tool(name, args):
    raise AssertionError(f"unexpected tool call {name}")


async def no_usage(usage):
    pass


async def collect_usage(sink):
    async def on_usage(usage: Usage):
        sink.append(usage)
    return on_usage


TOOLS = [{"type": "function", "function": {"name": "get_weather", "parameters": {"type": "object", "properties": {}}}}]


async def test_plain_answer(fake):
    fake.queue.append(ok(completion("Ciao, sono Tha!")))
    new = await run_turn(config(fake.base_url), [], "Ciao", [], no_tool, no_usage, "en")
    assert new == [
        {"role": "user", "content": "Ciao"},
        {"role": "assistant", "content": "Ciao, sono Tha!"},
    ]
    assert fake.bodies[0]["messages"][0]["role"] == "system"
    assert "Tha" in fake.bodies[0]["messages"][0]["content"]
    assert "tools" not in fake.bodies[0]


async def test_history_is_sent_before_new_messages(fake):
    fake.queue.append(ok(completion("Sì.")))
    history = [{"role": "user", "content": "prima"}, {"role": "assistant", "content": "ok"}]
    await run_turn(config(fake.base_url), history, "adesso", [], no_tool, no_usage, "en")
    sent = fake.bodies[0]["messages"]
    assert [m["content"] for m in sent[1:]] == ["prima", "ok", "adesso"]


async def test_tool_call_then_answer(fake):
    fake.queue.append(ok(completion(None, [("c1", "get_weather", "{}")])))
    fake.queue.append(ok(completion("Fa sereno.")))
    calls = []

    async def call_tool(name, args):
        calls.append((name, args))
        return '{"temperatura": 12}'

    new = await run_turn(config(fake.base_url), [], "che tempo fa?", TOOLS, call_tool, no_usage, "en")

    assert calls == [("get_weather", {})]
    assert new[1]["role"] == "assistant" and new[1]["tool_calls"][0]["id"] == "c1"
    assert new[2] == {"role": "tool", "tool_call_id": "c1", "content": '{"temperatura": 12}'}
    assert new[3] == {"role": "assistant", "content": "Fa sereno."}
    assert len(fake.bodies) == 2


async def test_two_parallel_tool_calls_run_concurrently(fake):
    fake.queue.append(ok(completion(None, [("a", "one", "{}"), ("b", "two", "{}")])))
    fake.queue.append(ok(completion("Fatto.")))
    started = {}
    both_started = asyncio.Event()

    async def call_tool(name, args):
        started[name] = True
        if len(started) == 2:
            both_started.set()
        # Sequential execution would never set the event: the first call would wait forever.
        await asyncio.wait_for(both_started.wait(), 2)
        return f"risultato {name}"

    new = await run_turn(config(fake.base_url), [], "due cose", TOOLS, call_tool, no_usage, "en")

    tool_msgs = [m for m in new if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"]
    assert [m["content"] for m in tool_msgs] == ["risultato one", "risultato two"]


async def test_invalid_json_arguments_get_error_result(fake):
    fake.queue.append(ok(completion(None, [("c1", "get_weather", "{bad")])))
    fake.queue.append(ok(completion("Non posso.")))

    async def call_tool(name, args):
        raise AssertionError("must not be called with invalid arguments")

    new = await run_turn(config(fake.base_url), [], "x", TOOLS, call_tool, no_usage, "en")
    tool_msg = next(m for m in new if m["role"] == "tool")
    assert tool_msg["tool_call_id"] == "c1"
    assert tool_msg["content"].startswith("Errore: ")


async def test_tool_exception_becomes_error_result(fake):
    fake.queue.append(ok(completion(None, [("c1", "get_weather", "{}")])))
    fake.queue.append(ok(completion("Scusa, non ci riesco.")))

    async def call_tool(name, args):
        raise RuntimeError("boom")

    new = await run_turn(config(fake.base_url), [], "x", TOOLS, call_tool, no_usage, "en")
    assert new[2] == {"role": "tool", "tool_call_id": "c1", "content": "Errore: boom"}
    assert new[-1]["content"] == "Scusa, non ci riesco."


async def test_third_round_forces_text_answer(fake):
    fake.queue.append(ok(completion(None, [("c1", "get_weather", "{}")])))
    fake.queue.append(ok(completion(None, [("c2", "get_weather", "{}")])))
    fake.queue.append(ok(completion("Ecco la risposta.")))

    async def call_tool(name, args):
        return "ok"

    new = await run_turn(config(fake.base_url), [], "x", TOOLS, call_tool, no_usage, "en")

    assert len(fake.bodies) == 3
    assert "tool_choice" not in fake.bodies[0]
    assert "tool_choice" not in fake.bodies[1]
    assert fake.bodies[2]["tool_choice"] == "none"
    assert new[-1] == {"role": "assistant", "content": "Ecco la risposta."}


async def test_model_ignoring_tool_choice_none_stops_after_three_calls(fake):
    for i in range(3):
        fake.queue.append(ok(completion(None, [(f"c{i}", "get_weather", "{}")])))

    async def call_tool(name, args):
        return "ok"

    new = await run_turn(config(fake.base_url), [], "x", TOOLS, call_tool, no_usage, "en")
    assert len(fake.bodies) == 3
    assert new[-1] == {"role": "assistant", "content": TEXTS["en"]["fallback"]}


async def test_empty_answer_gets_fallback(fake):
    fake.queue.append(ok(completion("   ")))
    new = await run_turn(config(fake.base_url), [], "x", [], no_tool, no_usage, "en")
    assert new[-1] == {"role": "assistant", "content": TEXTS["en"]["fallback"]}


async def test_extra_reasoning_field_is_not_stored_or_resent(fake):
    fake.queue.append(ok(completion(None, [("c1", "get_weather", "{}")], extra={"reasoning": "thinking..."})))
    fake.queue.append(ok(completion("Fatto.")))

    async def call_tool(name, args):
        return "ok"

    new = await run_turn(config(fake.base_url), [], "x", TOOLS, call_tool, no_usage, "en")

    assert "reasoning" not in new[1]
    assert set(new[1]) == {"role", "content", "tool_calls"}
    assert set(new[1]["tool_calls"][0]) == {"id", "type", "function"}
    assert "reasoning" not in json.dumps(fake.bodies[1])


async def test_usage_and_remaining_header_are_reported(fake):
    fake.queue.append(ok(completion("Ciao.", usage=(120, 7)), {
        "x-ratelimit-remaining-requests": "42", "x-ratelimit-limit-requests": "100",
    }))
    seen = []
    await run_turn(config(fake.base_url), [], "x", [], no_tool, await collect_usage(seen), "en")
    assert seen == [Usage(prompt_tokens=120, completion_tokens=7, remaining_requests=42, limit_requests=100)]


async def test_missing_remaining_header_is_none(fake):
    fake.queue.append(ok(completion("Ciao.")))
    seen = []
    await run_turn(config(fake.base_url), [], "x", [], no_tool, await collect_usage(seen), "en")
    assert seen[0].remaining_requests is None
    assert seen[0].limit_requests is None


async def test_non_integer_remaining_header_is_none(fake):
    fake.queue.append(ok(completion("Ciao."), {"x-ratelimit-remaining-requests": "molte", "x-ratelimit-limit-requests": "molte"}))
    seen = []
    await run_turn(config(fake.base_url), [], "x", [], no_tool, await collect_usage(seen), "en")
    assert seen[0].remaining_requests is None
    assert seen[0].limit_requests is None


async def test_missing_key_raises_before_any_request(fake):
    with pytest.raises(MissingKey) as info:
        await run_turn(config(fake.base_url, api_key=None), [], "x", [], no_tool, no_usage, "en")
    assert info.value.code == "missing_key"
    assert fake.bodies == []


async def test_401_is_rejected_key(fake):
    fake.default = (401, {"error": {"message": "bad key"}}, {})
    with pytest.raises(RejectedKey) as info:
        await run_turn(config(fake.base_url), [], "x", [], no_tool, no_usage, "en")
    assert isinstance(info.value.__cause__, llm.openai.AuthenticationError)


async def test_429_is_rate_limited(fake):
    fake.default = (429, {"error": {"message": "slow down"}}, {})
    with pytest.raises(RateLimited):
        await run_turn(config(fake.base_url), [], "x", [], no_tool, no_usage, "en")


async def test_connection_error_is_unreachable():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]  # nothing listens on this port once the socket is closed
    with pytest.raises(Unreachable):
        await run_turn(config(f"http://127.0.0.1:{port}/v1"), [], "x", [], no_tool, no_usage, "en")


async def test_500_is_unreachable(fake):
    fake.default = (500, {"error": {"message": "internal"}}, {})
    with pytest.raises(Unreachable) as info:
        await run_turn(config(fake.base_url), [], "x", [], no_tool, no_usage, "en")
    assert isinstance(info.value.__cause__, llm.openai.InternalServerError)


@pytest.mark.parametrize("language", ["en", "it"])
def test_error_codes_have_speakable_texts(language):
    for cls in (MissingKey, RejectedKey, RateLimited, Unreachable, llm.GenericError):
        text = TEXTS[language][cls.code]
        assert text and text.endswith(".")
        assert "\n" not in text


async def test_system_prompt_and_fallback_follow_language(fake):
    fake.queue.append(ok(completion("")))
    new = await run_turn(config(fake.base_url), [], "x", [], no_tool, no_usage, "it")
    system = fake.bodies[0]["messages"][0]["content"]
    assert system.startswith(TEXTS["it"]["system_prompt"])
    assert "Adesso è " in system
    assert new[-1]["content"] == TEXTS["it"]["fallback"]
