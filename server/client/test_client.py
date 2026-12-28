"""Fake board: streams WAV questions to the server like the real device and saves the spoken answer.

    python client/test_client.py question.wav [more.wav ...] --url ws://localhost:8000/xiaozhi/v1/
    python client/test_client.py question.wav --pair http://localhost:8001/xiaozhi/ota/   # first pairing
    python client/test_client.py question.wav --token TOKEN                              # later runs
"""
import argparse
import asyncio
import json
import sys
import time
import uuid
import wave
from collections import deque
from pathlib import Path

import httpx
import numpy as np
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.audio import FRAME_OUT, RATE_IN, RATE_OUT, OpusDecoder, OpusEncoder, resample  # noqa: E402

FRAME_SECONDS = 0.06
QUEUE_LIMIT = 20
TURN_TIMEOUT = 60
SPEECH_LEVEL = 500  # int16 amplitude below this counts as silence when timing the answer


OPTIONAL = {("self.show_dashboard", "data"), ("self.show_dashboard", "seconds")}


def _tool(name: str, description: str, /, **props) -> dict:
    schema = {"type": "object", "properties": props, "required": [p for p in props if (name, p) not in OPTIONAL]}
    return {"name": name, "description": description, "inputSchema": schema}


TOOLS = [
    _tool("self.show_face", "Show an emotion on the face.", emotion={"type": "string"}),
    _tool("self.show_dashboard", "Show a dashboard on the screen.",
          name={"type": "string", "enum": ["meteo", "orologio", "timer", "consumi", "stato", "none"]},
          data={"type": "string", "description": "Filled by the server."},
          seconds={"type": "integer", "description": "Filled by the server."}),
    _tool("self.set_timer", "Start a countdown timer.", seconds={"type": "integer"}),
    _tool("self.cancel_timer", "Cancel the running timer."),
    _tool("self.screen.set_brightness", "Set the brightness of the screen.", brightness={"type": "integer"}),
    _tool("self.audio_speaker.set_volume", "Set the volume of the audio speaker.", volume={"type": "integer"}),
]


def load_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as f:
        if f.getsampwidth() != 2:
            sys.exit(f"{path}: only 16-bit PCM WAV is supported")
        pcm = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
        pcm = pcm.reshape(-1, f.getnchannels()).mean(axis=1).astype(np.int16)
        return resample(pcm, f.getframerate(), RATE_IN)


class Board:
    def __init__(self, ws, mode: str):
        self.ws = ws
        self.mode = mode
        self.encoder = OpusEncoder()
        self.decoder = OpusDecoder()
        self.speaking = False
        self.listening = False
        self.queue: deque = deque()
        self.overflow = False
        self.answer: list[np.ndarray] = []
        self.events: asyncio.Queue = asyncio.Queue()
        self.volume, self.brightness = 70, 80  # sent in the status report

    async def send(self, **message) -> None:
        await self.ws.send(json.dumps(message))

    async def listen(self) -> None:
        self.listening = True
        await self.send(type="listen", state="start", mode=self.mode)

    async def receive(self) -> None:
        try:
            async for message in self.ws:
                if isinstance(message, bytes):
                    self._on_audio(message)
                    continue
                data = json.loads(message)
                kind = data.get("type")
                if kind == "mcp":
                    await self._on_mcp(data["payload"])
                    continue
                if kind == "stt":
                    print(f"STT {data['text']}", flush=True)
                elif kind == "llm":
                    print(f"LLM {data['emotion']}", flush=True)
                elif kind == "alert":
                    print(f"ALERT {data['message']}", flush=True)
                elif kind == "tts" and data["state"] == "sentence_start":
                    print(f"SAY {data['text']}", flush=True)
                    continue
                elif kind == "tts":
                    self.speaking = data["state"] == "start"
                    kind = f"tts_{data['state']}"
                self.events.put_nowait((kind, time.monotonic()))
        finally:
            self.events.put_nowait(("closed", time.monotonic()))

    def _on_audio(self, packet: bytes) -> None:
        if not self.speaking:
            print("WARNING audio outside tts start/stop dropped", flush=True)
            return
        self.queue.append(packet)
        self.overflow |= len(self.queue) > QUEUE_LIMIT
        self.events.put_nowait(("audio", time.monotonic()))

    async def play(self) -> None:
        tick = time.monotonic()
        while True:
            if self.queue:
                self.answer.append(self.decoder.decode(self.queue.popleft()))
            tick += FRAME_SECONDS
            await asyncio.sleep(max(0, tick - time.monotonic()))

    async def _on_mcp(self, request: dict) -> None:
        if "id" not in request:
            return
        method, params = request["method"], request.get("params", {})
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "fake-board", "version": "1.0"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        else:
            print(f"TOOL {params['name']} {json.dumps(params.get('arguments', {}))}", flush=True)
            if params["name"] == "self.screen.set_brightness":
                self.brightness = params["arguments"]["brightness"]
            elif params["name"] == "self.audio_speaker.set_volume":
                self.volume = params["arguments"]["volume"]
            result = {"content": [{"type": "text", "text": "ok"}]}
        await self.send(type="mcp", payload={"jsonrpc": "2.0", "id": request["id"], "result": result})

    async def ask(self, pcm: np.ndarray) -> bool:
        """Say one question and wait for the whole answer. False on timeout or closed socket."""
        loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > SPEECH_LEVEL)
        speech_end = int(loud[-1]) if len(loud) else len(pcm)
        up = resample(pcm, RATE_IN, RATE_OUT)
        deadline = time.monotonic() + TURN_TIMEOUT
        while not self.events.empty():
            self.events.get_nowait()
        if not self.listening:
            await self.listen()

        sent, tick, last_speech, heard, first_audio = 0, time.monotonic(), None, False, None
        while time.monotonic() < deadline:
            # The board records only while listening; trailing silence follows the question until `stt`.
            if self.listening and not heard:
                chunk = up[sent * FRAME_OUT:(sent + 1) * FRAME_OUT]
                if self.mode == "manual" and not len(chunk):
                    await self.send(type="listen", state="stop")
                    self.listening = False
                else:
                    await self.ws.send(self.encoder.encode(chunk if len(chunk) else np.zeros(FRAME_OUT, np.int16))[0])
                    sent += 1
                    if last_speech is None and sent * FRAME_OUT * RATE_IN >= speech_end * RATE_OUT:
                        last_speech = time.monotonic()
            tick += FRAME_SECONDS
            await asyncio.sleep(max(0, tick - time.monotonic()))

            while not self.events.empty():
                kind, at = self.events.get_nowait()
                if kind == "closed":
                    print("ERROR connection closed by the server")
                    return False
                if kind == "stt":
                    heard = True
                elif kind == "audio" and heard and first_audio is None:
                    first_audio = at
                    print(f"LATENCY {at - (last_speech or at):.2f}s from last speech to first audio", flush=True)
                elif kind == "tts_start" and self.mode != "realtime":
                    self.listening = False
                elif kind == "tts_stop":
                    if self.mode == "auto":
                        await self.listen()
                    if heard:
                        return True
                    sent, last_speech = 0, None  # interrupted before being heard: ask again
                elif kind == "alert" and last_speech is not None and not heard and not self.speaking:
                    # The utterance got only an alert (missing key): the turn is over.
                    await asyncio.sleep(1)
                    if self.events.empty():
                        return True
        print("ERROR timeout")
        return False


async def pair(ota_url: str, device_id: str) -> tuple[str | None, str]:
    """Activate the board if the OTA server asks for it. Returns (token, websocket url); no token if the board already has one."""
    headers = {"Device-Id": device_id, "Client-Id": str(uuid.uuid5(uuid.NAMESPACE_DNS, device_id))}
    async with httpx.AsyncClient(timeout=10) as http:
        data = (await http.post(ota_url, headers=headers, json={})).raise_for_status().json()
        if "activation" in data:
            print(f"ACTIVATION {data['activation']['message']}", flush=True)
            while True:
                status = (await http.post(ota_url + "activate", headers=headers, json={})).status_code
                if status == 200:
                    break
                if status != 202:
                    raise RuntimeError(f"activation failed: HTTP {status}")
                await asyncio.sleep(3)
            data = (await http.post(ota_url, headers=headers, json={})).raise_for_status().json()
    websocket = data["websocket"]
    token = websocket.get("token")
    if token:
        print(f"TOKEN {token}", flush=True)
        print("NOTE the server sends the token only once: pass it with --token next time", flush=True)
    return token, websocket["url"]


async def report_status(ws_url: str, headers: dict, board: Board) -> None:
    """The status report of a real board. Only a paired board, on the device port, has the route."""
    url = ws_url.replace("ws", "http", 1).replace("/xiaozhi/v1/", "/xiaozhi/status")
    async with httpx.AsyncClient(timeout=15) as http:
        while True:
            report = {"volume": board.volume, "brightness": board.brightness, "battery": 76,
                      "firmware": "test-client", "ringing": False}
            try:
                (await http.post(url, headers=headers, json=report)).raise_for_status()
            except httpx.HTTPError as err:
                print(f"WARNING status report failed: {err}", flush=True)
                await asyncio.sleep(5)
            await asyncio.sleep(1)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wavs", nargs="+")
    parser.add_argument("--url", default="ws://localhost:8000/xiaozhi/v1/")
    parser.add_argument("--out", default="answer.wav")
    parser.add_argument("--mode", choices=["auto", "manual", "realtime"], default="auto")
    parser.add_argument("--device-id", default="test-client")
    parser.add_argument("--pair", metavar="OTA_URL", help="pair the board through the OTA server first")
    parser.add_argument("--token", help="token of an already paired board, sent as Authorization: Bearer")
    args = parser.parse_args()
    questions = [load_wav(path) for path in args.wavs]

    token, url = args.token, args.url
    if args.pair:
        try:
            server_token, server_url = await pair(args.pair, args.device_id)
        except (httpx.HTTPError, RuntimeError) as err:
            print(f"ERROR pairing failed: {err}")
            return 1
        if server_token is None and args.token is None:
            print("ERROR This board is already paired: pass --token, or remove it from the web page and pair again")
            return 1
        token, url = server_token or args.token, server_url
    headers = {"Device-Id": args.device_id}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async with websockets.connect(url, additional_headers=headers) as ws:
        board = Board(ws, args.mode)
        await board.send(type="hello", version=1, transport="websocket", features={"mcp": True},
                         audio_params={"format": "opus", "sample_rate": RATE_IN, "channels": 1, "frame_duration": 60})
        hello = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if hello.get("type") != "hello":
            print("ERROR no hello from the server")
            return 1
        tasks = [asyncio.create_task(board.receive()), asyncio.create_task(board.play())]
        if token:
            tasks.append(asyncio.create_task(report_status(url, headers, board)))
            await asyncio.sleep(0.5)  # the first report must be there before the first question
        ok = True
        for pcm in questions:
            ok = await board.ask(pcm)
            while board.queue:
                await asyncio.sleep(FRAME_SECONDS)
            if not ok:
                break
        for task in tasks:
            task.cancel()

    audio = np.concatenate(board.answer) if board.answer else np.zeros(0, np.float32)
    with wave.open(args.out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE_IN)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f"ANSWER {args.out} {len(audio) / RATE_IN:.1f}s")
    if board.overflow:
        print(f"ERROR playback queue exceeded {QUEUE_LIMIT} frames")
    return 0 if ok and not board.overflow else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
