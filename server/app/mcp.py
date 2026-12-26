import asyncio
import itertools
import re
from collections.abc import Awaitable, Callable

PROTOCOL_VERSION = "2024-11-05"
MAX_PAGES = 20
_INVALID_NAME_CHARS = re.compile(r"[^a-zA-Z0-9_-]")


class McpError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _unique_name(mcp_name: str, taken: set[str]) -> str:
    base = _INVALID_NAME_CHARS.sub("_", mcp_name)[:64] or "tool"
    name, n = base, 2
    while name in taken:
        suffix = f"_{n}"
        name = base[: 64 - len(suffix)] + suffix
        n += 1
    return name


class McpClient:
    def __init__(self, send: Callable[[dict], Awaitable[None]], timeout: float = 5.0):
        self._send = send
        self._timeout = timeout
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._tools: list[dict] = []  # OpenAI-format definitions
        self._openai_to_mcp: dict[str, str] = {}

    @property
    def tools(self) -> list[dict]:
        return list(self._tools)

    async def start(self) -> None:
        await self._request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "tha-server", "version": "1.0"},
        })
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

        cursor = ""
        for _ in range(MAX_PAGES):
            result = await self._request("tools/list", {"cursor": cursor})
            for tool in result.get("tools", []):
                self._add_tool(tool)
            cursor = result.get("nextCursor") or ""
            if not cursor:
                break

    def _add_tool(self, tool: dict) -> None:
        mcp_name = tool["name"]
        name = _unique_name(mcp_name, set(self._openai_to_mcp))
        self._openai_to_mcp[name] = mcp_name
        self._tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": tool.get("description", ""),
                "parameters": tool.get("inputSchema") or {"type": "object", "properties": {}},
            },
        })

    def handle(self, payload: dict) -> None:
        if not isinstance(payload, dict):
            return
        req_id = payload.get("id")
        if not isinstance(req_id, int) or isinstance(req_id, bool):
            return
        if "result" not in payload and "error" not in payload:
            return
        fut = self._pending.get(req_id)
        if fut is not None and not fut.done():
            fut.set_result(payload)

    def find(self, mcp_name: str) -> str | None:
        """The name the model sees for a device tool, or None if the board does not offer it."""
        return next((o for o, m in self._openai_to_mcp.items() if m == mcp_name), None)

    async def call(self, openai_name: str, args: dict) -> str:
        mcp_name = self._openai_to_mcp.get(openai_name)
        if mcp_name is None:
            return "Errore: strumento sconosciuto"
        try:
            result = await self._request("tools/call", {"name": mcp_name, "arguments": args})
        except TimeoutError:
            return "Errore: timeout"
        except McpError as err:
            return f"Errore: {err.message}"

        content = result.get("content") or []
        text = "\n".join(item.get("text", "") for item in content if isinstance(item, dict))
        if result.get("isError"):
            return f"Errore: {text or 'strumento fallito'}"
        return text

    def close(self) -> None:
        for fut in list(self._pending.values()):
            fut.cancel()

    async def _request(self, method: str, params: dict) -> dict:
        req_id = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        try:
            await self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            payload = await asyncio.wait_for(fut, self._timeout)
        finally:
            self._pending.pop(req_id, None)

        if "error" in payload:
            error = payload["error"] if isinstance(payload["error"], dict) else {}
            raise McpError(error.get("message", "errore sconosciuto"))
        result = payload.get("result")
        return result if isinstance(result, dict) else {}
