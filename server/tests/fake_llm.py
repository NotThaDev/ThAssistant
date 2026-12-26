"""Tiny OpenAI-compatible server for end-to-end runs without a real key: python tests/fake_llm.py [port]."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WRONG_KEY = "Bearer wrong-key"  # any request with it gets 401, so the key-rejected path can be tested


def reply(messages: list[dict]) -> dict:
    last = messages[-1]
    if last["role"] == "tool":
        results = [m["content"] for m in messages if m["role"] == "tool"]
        try:
            data = next(json.loads(r) for r in reversed(results) if r.startswith("{"))
            text = (f"A {data['citta']} ci sono {data['temperatura']} gradi. "
                    f"Il cielo è {data['condizione'].lower()}.")
        except StopIteration:
            text = ("Non riesco a leggere il meteo." if results[-1].startswith("Errore: meteo")
                    else "Fatto.")
        return {"role": "assistant", "content": text}
    if "timer" in (last.get("content") or "").lower():
        calls = [("self_set_timer", {"seconds": 600})]
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)]}
    if "tempo" in (last.get("content") or "").lower():
        calls = [("get_weather", {}), ("self_show_dashboard", {"name": "meteo"})]
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)]}
    return {"role": "assistant", "content": "Ciao, sono Tha."}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Authorization") == WRONG_KEY:
            return self._send(401, {"error": {"message": "invalid api key"}})
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [
                {"id": i, "object": "model"} for i in ("fake-model", "fake-model-2")]})
        self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") == WRONG_KEY:
            return self._send(401, {"error": {"message": "invalid api key"}})
        self._send(200, {
            "id": "fake", "object": "chat.completion", "created": 0, "model": request["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": reply(request["messages"])}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 9999), Handler).serve_forever()
