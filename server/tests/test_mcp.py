import asyncio
import re

import pytest

from app.mcp import McpClient

NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class FakeDevice:
    """Answers JSON-RPC requests. `handler(payload)` returns the reply payload, or None to stay silent."""

    def __init__(self, handler=None):
        self.client: McpClient | None = None
        self.sent: list[dict] = []
        self.handler = handler or self.default_handler

    async def send(self, payload: dict) -> None:
        self.sent.append(payload)
        if "id" not in payload:
            return
        handler = self.default_handler if payload["method"] == "initialize" else self.handler
        reply = handler(payload)
        if reply is not None:
            self.client.handle(reply)

    @staticmethod
    def default_handler(payload: dict):
        method = payload["method"]
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"protocolVersion": "2024-11-05"}}
        if method == "tools/list":
            cursor = payload["params"]["cursor"]
            if cursor == "":
                result = {"tools": [{"name": "page1_tool", "description": "first", "inputSchema": {"type": "object"}}],
                          "nextCursor": "p2"}
            else:
                result = {"tools": [{"name": "page2_tool", "description": "second"}], "nextCursor": ""}
            return {"jsonrpc": "2.0", "id": payload["id"], "result": result}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {"content": [{"type": "text", "text": "ok"}]}}


def make_client(device: FakeDevice, timeout: float = 0.5) -> McpClient:
    client = McpClient(device.send, timeout=timeout)
    device.client = client
    return client


async def test_start_handshake_and_two_pages():
    device = FakeDevice()
    client = make_client(device)
    await client.start()

    methods = [p["method"] for p in device.sent]
    assert methods == ["initialize", "notifications/initialized", "tools/list", "tools/list"]

    init = device.sent[0]
    assert init["id"] == 1
    assert init["params"]["protocolVersion"] == "2024-11-05"
    assert init["params"]["clientInfo"] == {"name": "tha-server", "version": "1.0"}
    assert "id" not in device.sent[1]
    assert device.sent[2]["id"] == 2 and device.sent[2]["params"] == {"cursor": ""}
    assert device.sent[3]["id"] == 3 and device.sent[3]["params"] == {"cursor": "p2"}

    names = [t["function"]["name"] for t in client.tools]
    assert names == ["page1_tool", "page2_tool"]
    assert client.tools[0]["type"] == "function"
    assert client.tools[0]["function"]["parameters"] == {"type": "object"}
    assert client.tools[1]["function"]["parameters"] == {"type": "object", "properties": {}}


async def test_name_with_dots_is_mapped_and_called_with_original_name():
    device = FakeDevice()
    client = make_client(device)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"tools": [{"name": "self.audio_speaker.set_volume"}]}}
        if payload["method"] == "tools/call":
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"content": [{"type": "text", "text": "volume "}, {"type": "text", "text": "50"}]}}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {}}

    device.handler = handler
    await client.start()

    openai_name = client.tools[0]["function"]["name"]
    assert openai_name == "self_audio_speaker_set_volume"
    assert NAME_RE.match(openai_name)

    assert await client.call(openai_name, {"v": 50}) == "volume \n50"
    call = device.sent[-1]
    assert call["method"] == "tools/call"
    assert call["params"] == {"name": "self.audio_speaker.set_volume", "arguments": {"v": 50}}


async def test_name_collision_gets_numeric_suffix():
    device = FakeDevice()
    client = make_client(device)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"tools": [{"name": "a.b"}, {"name": "a_b"}, {"name": "a-b"}]}}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {"content": []}}

    device.handler = handler
    await client.start()

    names = [t["function"]["name"] for t in client.tools]
    assert names == ["a_b", "a_b_2", "a-b"]


async def test_long_name_is_truncated_to_64_chars_and_collisions_still_fit():
    device = FakeDevice()
    client = make_client(device)
    long_name = "x" * 80

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"tools": [{"name": long_name}, {"name": long_name}]}}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {"content": []}}

    device.handler = handler
    await client.start()

    names = [t["function"]["name"] for t in client.tools]
    assert all(NAME_RE.match(n) for n in names)
    assert len(set(names)) == 2


async def test_json_rpc_error_becomes_error_string():
    device = FakeDevice()
    client = make_client(device)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "t"}]}}
        return {"jsonrpc": "2.0", "id": payload["id"], "error": {"code": -32000, "message": "device busy"}}

    device.handler = handler
    await client.start()

    assert await client.call("t", {}) == "Errore: device busy"
    assert client._pending == {}


async def test_is_error_result_becomes_error_string():
    device = FakeDevice()
    client = make_client(device)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "t"}]}}
        return {"jsonrpc": "2.0", "id": payload["id"],
                "result": {"isError": True, "content": [{"type": "text", "text": "no speaker"}]}}

    device.handler = handler
    await client.start()

    assert await client.call("t", {}) == "Errore: no speaker"


async def test_unknown_tool_name():
    client = make_client(FakeDevice())
    assert await client.call("does_not_exist", {}) == "Errore: strumento sconosciuto"


async def test_timeout_becomes_error_string_and_pending_is_cleared():
    device = FakeDevice()
    client = make_client(device, timeout=0.05)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "t"}]}}
        return None  # the device never answers tools/call

    device.handler = handler
    await client.start()

    assert await client.call("t", {}) == "Errore: timeout"
    assert client._pending == {}


async def test_late_reply_after_timeout_is_ignored():
    device = FakeDevice()
    client = make_client(device, timeout=0.05)
    late = []

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "t"}]}}
        late.append(payload["id"])
        return None

    device.handler = handler
    await client.start()
    assert await client.call("t", {}) == "Errore: timeout"

    # The reply arrives after the timeout: it must be ignored without raising.
    client.handle({"jsonrpc": "2.0", "id": late[0], "result": {"content": [{"type": "text", "text": "tardi"}]}})
    assert client._pending == {}


async def test_malformed_payloads_are_ignored():
    client = make_client(FakeDevice())
    client.handle("not a dict")
    client.handle({"jsonrpc": "2.0", "id": "7", "result": {}})
    client.handle({"jsonrpc": "2.0", "id": ["x"], "result": {}})
    client.handle({"jsonrpc": "2.0", "id": 99, "result": {}})  # unknown id
    client.handle({"jsonrpc": "2.0", "id": 1})  # neither result nor error
    assert client._pending == {}


async def test_close_cancels_pending_calls():
    device = FakeDevice()
    client = make_client(device, timeout=5)

    def handler(payload):
        if payload["method"] == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "t"}]}}
        return None

    device.handler = handler
    await client.start()

    task = asyncio.create_task(client.call("t", {}))
    await asyncio.sleep(0.01)
    assert len(client._pending) == 1
    client.close()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert client._pending == {}
