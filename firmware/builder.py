"""The builder service: builds the code of this folder when the server asks. Runs in the ESP-IDF image, see docker-compose.yml.

GET /        the state of the build
POST /build  starts it, unless the last build is still good
"""
import hashlib
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
LATEST = SOURCE.parent / "server/firmware/local/latest"  # the version of the last complete build
BUILD = Path("/build")
LAST = BUILD / "last.json"  # which sources gave which version
STEP = re.compile(r"^\[(\d+)/(\d+)\]")

# "done" is only for a build asked since the start: "version" is the one to install.
state = {"state": "idle", "percent": 0, "version": None, "error": None}
lock = threading.Lock()


def source_hash() -> str:
    digest = hashlib.sha256()
    for path in sorted(SOURCE.rglob("*")):
        relative = path.relative_to(SOURCE)
        if path.is_file() and not {".build", "tests", "__pycache__", ".DS_Store"} & set(relative.parts):
            digest.update(f"{relative}\0{path.stat().st_size}\0".encode() + path.read_bytes())
    return digest.hexdigest()


def is_fresh(source: str) -> bool:
    try:
        return json.loads(LAST.read_text()) == {"source": source, "version": LATEST.read_text().strip()}
    except (OSError, ValueError):
        return False


def first_errors(lines: list[str]) -> str:
    errors = [line for line in lines if "error:" in line.lower() or line.startswith("FAILED")]
    return "\n".join(line[:300] for line in (errors[:5] or lines[-5:]))


def build() -> None:
    try:
        source = source_hash()  # before the build: a change made meanwhile needs another one
        if not is_fresh(source):
            lines, steps = [], 0
            with subprocess.Popen(["bash", SOURCE / "install.sh", "--local"], text=True, errors="replace",
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                for line in process.stdout:
                    print(line, end="", flush=True)
                    lines.append(line.rstrip())
                    if (step := STEP.match(line)) and int(step[2]) >= steps:  # the bootloader has its own, shorter count
                        steps = int(step[2])
                        state["percent"] = max(state["percent"], int(step[1]) * 100 // steps)
            if process.returncode:
                state.update(state="failed", error=first_errors(lines))
                return
            LAST.write_text(json.dumps({"source": source, "version": LATEST.read_text().strip()}))
        state.update(state="done", percent=100, version=LATEST.read_text().strip())
    except Exception as e:  # the thread must never leave "building" behind
        state.update(state="failed", error=f"{type(e).__name__}: {e}")


class Handler(BaseHTTPRequestHandler):
    def answer(self, status: int) -> None:
        body = json.dumps(state).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.answer(200)

    def do_POST(self) -> None:
        if self.path != "/build":
            return self.send_error(404)
        with lock:
            if state["state"] != "building":
                state.update(state="building", percent=0, version=None, error=None)
                threading.Thread(target=build, daemon=True).start()
        self.answer(202)

    def log_message(self, *args) -> None:  # the page asks every second
        pass


if __name__ == "__main__":
    (BUILD / "xiaozhi/.git/index.lock").unlink(missing_ok=True)  # left by a container stopped during a build
    print(f"builder ready, {time.strftime('%H:%M:%S')}", flush=True)
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
