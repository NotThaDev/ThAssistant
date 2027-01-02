"""The real app over a real WebSocket, with fake VAD, STT, TTS and LLM."""
import asyncio
import json
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest
import pytest_asyncio
import uvicorn
import websockets

from app import computers, db, live, llm, main, session, stt, tts, weather
from app.audio import OpusEncoder
from app.config import settings
from app.main import app
from app.mcp import McpClient
from app.texts import TEXTS

SENTENCE = 0.6  # seconds of audio per fake sentence = 10 frames


class FakeEOU:
    """Loud audio is speech; 5 silent frames after it end the utterance (never in manual mode)."""

    def __init__(self, silence_ms=800):
        self.manual = silence_ms > 800
        self.speech_started = False
        self.silent = 0
        self.audio = np.zeros(1, np.float32)

    def feed(self, samples):
        if np.abs(samples).max(initial=0) > 0.1:
            self.speech_started, self.silent = True, 0
        else:
            self.silent += 1
        return self.speech_started and not self.manual and self.silent >= 5


class Fakes:
    def __init__(self):
        self.text = "ciao"
        self.answer = "Uno. Due. Tre."
        self.llm_error = None
        self.tts_error = None
        self.tool = None
        self.tool_result = None
        self.seconds = SENTENCE

    async def transcribe(self, audio):
        return self.text

    async def synthesize(self, sentence, language):
        if self.tts_error and sentence not in TEXTS["en"]["generic_error"]:
            raise self.tts_error
        return np.zeros(int(self.seconds * 24000), np.int16)

    async def run_turn(self, config, history, text, tools, call_tool, on_usage, language):
        if self.llm_error:
            raise self.llm_error
        if self.tool:
            self.tool_result = await call_tool(self.tool, {"seconds": 5})
        await on_usage(llm.Usage(1, 1, None))
        return [{"role": "user", "content": text}, {"role": "assistant", "content": self.answer}]


@pytest.fixture
def fakes(monkeypatch):
    f = Fakes()
    monkeypatch.setattr(session, "EndOfUtterance", FakeEOU)
    monkeypatch.setattr(stt, "transcribe", f.transcribe)
    monkeypatch.setattr(tts, "synthesize", f.synthesize)
    monkeypatch.setattr(llm, "run_turn", f.run_turn)
    return f


@pytest_asyncio.fixture
async def url(test_db, fakes):
    # lifespan off: test_db already opened the pool, and no models are needed.
    server = uvicorn.Server(uvicorn.Config(app, port=0, lifespan="off", ws="websockets", log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield f"ws://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/xiaozhi/v1/"
    server.should_exit = True
    await task


def packet(level: float) -> bytes:
    t = np.arange(1440) / 24000
    return OpusEncoder().encode((np.sin(2 * np.pi * 440 * t) * level * 32767).astype(np.int16))[0]


LOUD, QUIET = packet(0.8), packet(0)


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.log: list = []  # (time, dict | bytes)

    async def send(self, **message):
        await self.ws.send(json.dumps(message))

    async def listen(self, mode="auto"):
        await self.send(type="listen", state="start", mode=mode)

    async def say(self, loud=3, quiet=8):
        for p in [LOUD] * loud + [QUIET] * quiet:
            await self.ws.send(p)

    async def recv(self, timeout=3):
        message = await asyncio.wait_for(self.ws.recv(), timeout)
        if isinstance(message, str):
            message = json.loads(message)
        self.log.append((time.monotonic(), message))
        return message

    async def until(self, kind, state=None, timeout=5):
        while True:
            m = await self.recv(timeout)
            if isinstance(m, dict) and m["type"] == kind and m.get("state") == state:
                return m

    async def until_audio(self):
        while not isinstance(await self.recv(), bytes):
            pass

    async def drain(self, seconds=0.5):
        out = []
        try:
            while True:
                out.append(await self.recv(seconds))
        except TimeoutError:
            return out

    def kinds(self):
        out = []
        for _, m in self.log:
            kind = "audio" if isinstance(m, bytes) else ":".join(filter(None, [m["type"], m.get("state")]))
            if not out or out[-1] != kind:
                out.append(kind)
        return out

    def sentences(self):
        return [m["text"] for _, m in self.log if isinstance(m, dict) and m.get("state") == "sentence_start"]


async def connect(url, mcp=False):
    c = Client(await websockets.connect(url, additional_headers={"Device-Id": "dev"}))
    await c.send(type="hello", features={"mcp": mcp})
    c.hello = await c.recv()
    return c


def alerts(messages):
    return [m for m in messages if isinstance(m, dict) and m["type"] == "alert"]


async def test_hello(url):
    c = await connect(url)
    assert c.hello["type"] == "hello" and c.hello["transport"] == "websocket" and c.hello["session_id"]
    assert c.hello["audio_params"] == {"format": "opus", "sample_rate": 24000, "channels": 1, "frame_duration": 60}
    await c.ws.close()


async def test_no_hello_is_closed(url, monkeypatch):
    monkeypatch.setattr(session, "HELLO_TIMEOUT", 0.2)
    async with websockets.connect(url) as ws:
        with pytest.raises(websockets.ConnectionClosedOK):
            await asyncio.wait_for(ws.recv(), 2)


async def test_origin_rejected(url):
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(url, origin="http://evil.example")


async def test_full_turn_order_and_history(url):
    c = await connect(url)
    await c.send(type="nonsense")
    await c.ws.send("not json")
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    sentence = ["tts:sentence_start", "audio"]
    assert c.kinds() == ["hello", "llm", "stt", "tts:start", *sentence * 3, "tts:stop"]
    assert all(m["session_id"] == c.hello["session_id"] for _, m in c.log if isinstance(m, dict))
    assert [m["role"] for m in await db.get_history("dev")] == ["user", "assistant"]
    await c.ws.close()


async def test_newlines_split_sentences_and_markup_only_pieces_are_skipped(url, fakes):
    fakes.answer = "**Uno**\n🙂\nDue"
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    assert c.sentences() == ["Uno", "Due"]
    await c.ws.close()


async def test_silence_is_cut_only_before_the_first_sentence(url, fakes, monkeypatch):
    async def synthesize(sentence, language):
        return np.concatenate([np.zeros(14400, np.int16), np.full(14400, 8000, np.int16)])  # 0.6 s each

    monkeypatch.setattr(tts, "synthesize", synthesize)
    fakes.answer = "Uno. Due."
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    frames = []
    for _, m in c.log:
        if isinstance(m, bytes):
            frames[-1] += 1
        elif m.get("state") == "sentence_start":
            frames.append(0)
    assert frames == [12, 20]  # 80 ms + 0.6 s, then the whole 1.2 s
    await c.ws.close()


async def mcp_reply(c, request):
    result = {"content": [{"type": "text", "text": "done"}]}
    if request["method"] == "tools/list":
        result = {"tools": [{"name": "set_timer"}]}
    if "id" in request:
        await c.send(type="mcp", payload={"jsonrpc": "2.0", "id": request["id"], "result": result})


async def test_tool_call_reaches_device_without_deadlock(url, fakes):
    fakes.tool = "set_timer"
    c = await connect(url, mcp=True)
    await c.listen()
    await c.say()
    called = False
    while True:
        m = await c.recv()
        if isinstance(m, dict) and m["type"] == "mcp":
            called |= m["payload"].get("method") == "tools/call"
            await mcp_reply(c, m["payload"])
        elif isinstance(m, dict) and m.get("state") == "stop":
            break
    assert called and fakes.tool_result == "done"
    await c.ws.close()


async def test_mcp_start_failure_still_answers(url):
    c = await connect(url, mcp=True)
    request = (await c.recv())["payload"]
    await c.send(type="mcp", payload={"jsonrpc": "2.0", "id": request["id"], "error": {"message": "no"}})
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    assert "audio" in c.kinds()
    await c.ws.close()


async def test_abort_during_speech(url, fakes):
    fakes.seconds = 2
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until_audio()
    await c.send(type="abort")
    await c.until("tts", "stop")
    assert await c.drain() == []
    await c.ws.close()


async def test_abort_while_idle(url):
    c = await connect(url)
    await c.send(type="abort")
    assert [m["state"] for m in await c.drain()] == ["stop"]
    await c.ws.close()


async def test_listen_start_during_speech(url, fakes):
    fakes.seconds = 2
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until_audio()
    await c.listen()
    await c.until("tts", "stop")
    assert await c.drain() == []
    fakes.seconds = SENTENCE
    await c.say()
    await c.until("tts", "stop")
    await c.ws.close()


async def test_thinking_is_sent_before_stt(url):
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("stt")
    messages = [m for _, m in c.log if isinstance(m, dict)]
    assert (messages[1]["type"], messages[1]["emotion"]) == ("llm", "thinking")
    assert messages[2]["type"] == "stt"
    await c.ws.close()


async def test_empty_transcript_resumes_listening(url, fakes):
    fakes.text = ""
    c = await connect(url)
    await c.listen()
    await c.say()
    assert (await c.until("llm"))["emotion"] == "thinking"
    assert (await c.until("llm"))["emotion"] == "neutral"
    assert await c.drain() == []
    fakes.text = "ciao"
    await c.say()
    assert (await c.until("stt"))["text"] == "ciao"
    await c.ws.close()


async def test_missing_key(url, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", None)
    c = await connect(url)
    await c.listen()
    await c.until("tts", "stop")
    assert len(alerts(m for _, m in c.log)) == 1
    await c.listen()
    second = await c.drain()
    assert len(second) == 1 and len(alerts(second)) == 1
    assert c.kinds().count("tts:start") == 1
    # An utterance gets only the alert, and listening resumes by itself.
    for _ in range(2):
        await c.say()
        after = await c.drain()
        assert [m["type"] for m in after] == ["llm", "alert"]
    await c.ws.close()


async def test_rate_limited_then_recovers(url, fakes):
    fakes.llm_error = llm.RateLimited()
    c = await connect(url)
    await c.listen()
    await c.say()
    assert (await c.until("alert"))["message"] == TEXTS["en"]["rate_limited"]
    await c.until("tts", "stop")
    assert c.sentences()[0].startswith("I've reached")
    await c.listen()
    assert (await c.recv())["message"] == TEXTS["en"]["rate_limited"]
    fakes.llm_error = None
    await c.say()
    await c.until("tts", "stop")
    await c.listen()
    assert await c.drain() == []
    await c.ws.close()


async def test_alert_and_speech_follow_the_language_setting(url, fakes):
    await db.set_setting("language", "it")
    fakes.llm_error = llm.RateLimited()
    c = await connect(url)
    await c.listen()
    await c.say()
    alert = await c.until("alert")
    assert alert["status"] == TEXTS["it"]["alert_status"]
    assert alert["message"] == TEXTS["it"]["rate_limited"]
    await c.until("tts", "stop")
    assert c.sentences()[0].startswith("Ho raggiunto il limite")
    await c.ws.close()


async def test_unexpected_error_is_reported(url, fakes):
    fakes.llm_error = ValueError("boom")
    c = await connect(url)
    await c.listen()
    await c.say()
    assert (await c.until("alert"))["message"] == TEXTS["en"]["generic_error"]
    await c.until("tts", "stop")
    await c.ws.close()


async def test_tts_exception_still_stops(url, fakes):
    fakes.tts_error = RuntimeError("boom")
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    assert len(alerts(m for _, m in c.log)) == 1
    assert c.kinds().count("tts:stop") == 1 and "audio" in c.kinds()
    await c.ws.close()


async def test_manual_mode_ignores_silence(url):
    c = await connect(url)
    await c.listen("manual")
    await c.say(quiet=30)
    assert await c.drain() == []
    await c.send(type="listen", state="stop")
    await c.until("stt")
    await c.ws.close()


async def test_realtime_resumes_after_stop(url):
    c = await connect(url)
    await c.listen("realtime")
    for _ in range(2):
        await c.say()
        await c.until("tts", "stop")
    await c.ws.close()


async def test_pacing(url):
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    stop = c.log[-1][0]
    times = [at for at, m in c.log if isinstance(m, bytes)]
    assert len(times) == 30
    # Frames the board holds after each arrival, playing one every 60 ms from the first.
    queued = [i + 1 - int((at - times[0]) / 0.06) for i, at in enumerate(times)]
    assert max(queued) <= 6
    assert stop - times[0] >= 30 * 0.06 - 0.05  # not before the audio has been played
    await c.ws.close()


async def test_idle_closes_the_socket(url, monkeypatch):
    monkeypatch.setattr(session, "IDLE_SECONDS", 0.3)
    monkeypatch.setattr(session, "IDLE_POLL", 0.05)
    c = await connect(url)
    await c.listen()
    with pytest.raises(websockets.ConnectionClosedOK):
        await c.recv()


async def test_idle_session_is_gone_while_the_board_does_not_answer_the_close(fakes, monkeypatch):
    monkeypatch.setattr(session, "IDLE_SECONDS", 0)
    monkeypatch.setattr(session, "IDLE_POLL", 0.01)
    closing = asyncio.Event()

    class SilentBoard:
        async def close(self):
            closing.set()
            await asyncio.Event().wait()

    s = session.Session(SilentBoard(), "silent")
    live.register("silent", s)
    s.listen()
    task = asyncio.create_task(s._watch_idle())
    await asyncio.wait_for(closing.wait(), 2)
    assert live.session_of("silent") is None
    task.cancel()


async def test_noise_does_not_keep_the_conversation_open(url, fakes, monkeypatch):
    monkeypatch.setattr(session, "IDLE_SECONDS", 1.0)
    monkeypatch.setattr(session, "IDLE_POLL", 0.05)
    fakes.text = ""  # speech recognition finds no words
    c = await connect(url)
    await c.listen()
    start = time.monotonic()
    with pytest.raises(websockets.ConnectionClosed):
        while time.monotonic() - start < 3:
            await c.say()
            await asyncio.sleep(0.3)
    assert time.monotonic() - start < 2
    await c.ws.close()


async def test_disconnect_mid_speech_leaves_no_tasks(url, fakes):
    fakes.seconds = 2
    before = asyncio.all_tasks()
    c = await connect(url, mcp=True)
    await c.listen()
    await c.say()
    while True:
        m = await c.recv()
        if isinstance(m, bytes):
            break
        if m["type"] == "mcp":
            await mcp_reply(c, m["payload"])
    await c.ws.close()
    await asyncio.sleep(0.5)
    assert asyncio.all_tasks() - before == set()


@pytest.mark.parametrize("module, inner, call, args", [
    (tts, "_synthesize", "synthesize", ("x", "en")),
    (stt, "_transcribe", "transcribe", ("x",)),
])
async def test_cancelled_model_call_keeps_the_lock_until_its_thread_ends(monkeypatch, module, inner, call, args):
    release = threading.Event()
    monkeypatch.setattr(module, "_lock", asyncio.Lock())
    monkeypatch.setattr(module, inner, lambda *_: release.wait(2))
    task = asyncio.create_task(getattr(module, call)(*args))
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.wait([task])
    assert module._lock.locked()
    release.set()
    await asyncio.sleep(0.05)
    assert not module._lock.locked()


@pytest.fixture(autouse=True)
def no_errors_from_other_tests():
    session.LAST_MODEL_ERROR.clear()
    yield
    session.LAST_MODEL_ERROR.clear()


def device_reply(c, request, names=("self.show_face", "self.go_to_sleep"), calls=None):
    if request["method"] == "tools/call" and calls is not None:
        calls.append((request["params"]["name"], request["params"]["arguments"]))
    result = {"content": [{"type": "text", "text": "done"}]}
    if request["method"] == "tools/list":  # a name, or a whole tool definition with inputSchema
        result = {"tools": [n if isinstance(n, dict) else {"name": n} for n in names]}
    return c.send(type="mcp", payload={"jsonrpc": "2.0", "id": request["id"], "result": result})


async def until_stop_answering_device(c, calls, names=("self.show_face", "self.go_to_sleep")):
    while True:
        m = await c.recv()
        if isinstance(m, dict) and m["type"] == "mcp" and "id" in m["payload"]:
            await device_reply(c, m["payload"], names=names, calls=calls)
        elif isinstance(m, dict) and m.get("state") == "stop":
            return


async def test_local_commands_skip_the_model(url, fakes, monkeypatch):
    model_calls = []

    async def run_turn(*args):
        model_calls.append(args)
        return [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    monkeypatch.setattr(settings, "llm_api_key", None)  # local commands need no key
    c = await connect(url)
    await c.listen()
    await c.until("tts", "stop")  # the missing-key notice
    for text in ["What time is it?", "Che ore sono"]:
        await c.listen()
        await c.drain()
        fakes.text = text
        await c.say()
        await c.until("tts", "stop")
        assert c.sentences()[-1]
    assert model_calls == []
    assert [m["role"] for m in await db.get_history("dev")] == ["user", "assistant"] * 2
    await c.ws.close()


def fake_forecast(calls=None):
    async def forecast(city, lat, lon, day=0):
        if calls is not None:
            calls.append((city, day))
        return {"citta": city, "temperatura": None if day else 18, "condizione": "Sereno",
                "condizione_en": "Clear", "icona": "sun",
                "massima": 21, "minima": 12, "probabilita_pioggia": 10}
    return forecast


async def test_weather_without_city_is_answered_from_the_saved_city(url, fakes, monkeypatch):
    calls = []
    monkeypatch.setattr(weather, "forecast", fake_forecast(calls))
    fakes.text = "che tempo fa oggi"
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    spoken = " ".join(c.sentences())
    assert "Roma" in spoken and "18" in spoken and "10" in spoken and "Clear" in spoken
    assert calls == [("Roma", False)]
    await c.ws.close()


async def test_weather_for_another_city_is_local(url, fakes, monkeypatch):
    async def geocode(name):
        return ("Milano", 45.46, 9.19) if name == "milan" else None

    monkeypatch.setattr(weather, "geocode", geocode)
    monkeypatch.setattr(weather, "forecast", fake_forecast())
    fakes.text = "what's the weather in Milan tomorrow"
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    spoken = " ".join(c.sentences())
    assert "Milano" in spoken and fakes.answer not in spoken
    await c.ws.close()


async def test_weather_unknown_city_or_failure_is_a_local_sentence(url, fakes, monkeypatch):
    async def geocode(name):
        return None

    monkeypatch.setattr(weather, "geocode", geocode)
    fakes.text = "what's the weather in Atlantide"
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    assert "atlantide" in " ".join(c.sentences())
    await c.ws.close()


async def test_face_and_sleep_call_the_device_tools(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    fakes.text = "fai la faccia felice"
    await c.listen()
    await c.say()
    await until_stop_answering_device(c, calls)
    fakes.text = "vai a dormire"
    await c.listen()
    await c.say()
    await until_stop_answering_device(c, calls)
    assert calls == [("self.show_face", {"emotion": "happy"}), ("self.go_to_sleep", {})]
    await c.ws.close()


async def test_model_error_survives_a_new_connection(url, fakes):
    fakes.llm_error = llm.Unreachable()
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    await c.ws.close()

    c = await connect(url)
    await c.listen()
    assert (await c.recv())["type"] == "alert"  # sent again at the next listen
    fakes.llm_error = None
    await c.say()
    await c.until("tts", "stop")
    await c.ws.close()

    c = await connect(url)
    await c.listen()
    assert await c.drain() == []
    await c.ws.close()


async def test_history_sent_to_the_model_is_limited(url, fakes, monkeypatch):
    seen = []

    async def run_turn(config, history, *args):
        seen.append(history)
        return [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    await db.add_messages("dev", [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(12)
    ])
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    assert [m["content"] for m in seen[0]] == ["m6", "m7", "m8", "m9", "m10", "m11"]
    await c.ws.close()


SHOW = "self.show_dashboard"
BOARD = (SHOW, "self.show_face", "self.go_to_sleep", "self.set_timer")


async def say_and_wait_for_device(c, fakes, text, calls, names=BOARD):
    fakes.text = text
    await c.listen()
    await c.say()
    await until_stop_answering_device(c, calls, names=names)


async def test_local_weather_opens_the_meteo_dashboard(url, fakes, monkeypatch):
    monkeypatch.setattr(weather, "forecast", fake_forecast())
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "che tempo fa oggi", calls)
    name, args = calls[0]
    assert name == SHOW and args["name"] == "meteo"
    data = json.loads(args["data"])
    assert (data["city"], data["icon"], data["temp"]) == ("Roma", "sun", 18)
    assert args["seconds"] == 30
    await say_and_wait_for_device(c, fakes, "mostrami il meteo", calls)
    assert calls[-1][1]["name"] == "meteo" and "seconds" not in calls[-1][1]
    await c.ws.close()


async def test_tomorrow_weather_for_another_city_sends_that_city(url, fakes, monkeypatch):
    async def geocode(name):
        return ("Milano", 45.46, 9.19) if name == "milan" else None

    monkeypatch.setattr(weather, "geocode", geocode)
    monkeypatch.setattr(weather, "forecast", fake_forecast())
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "what's the weather in Milan tomorrow", calls)
    data = json.loads(calls[0][1]["data"])
    assert data["city"] == "Milano" and data["day"].startswith("Tomorrow ") and data["temp"] is None
    await c.ws.close()


async def test_weather_of_a_date_is_answered_without_the_model(url, fakes, monkeypatch):
    forecasts, calls = [], []
    monkeypatch.setattr(weather, "forecast", fake_forecast(forecasts))
    day = datetime.now(ZoneInfo("Europe/Rome")) + timedelta(days=3)
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, f"che tempo porta il {day.day}", calls)
    assert forecasts == [("Roma", 3)]
    assert json.loads(calls[0][1]["data"])["day"] == f"{day:%A %d/%m}"
    assert " ".join(c.sentences()).startswith(f"{day:%A %d} in Roma: Clear, high 21")
    await c.ws.close()


async def test_failing_local_weather_only_closes_the_dashboard(url, fakes, monkeypatch):
    async def forecast(*args, **kwargs):
        raise weather.WeatherUnavailable()

    monkeypatch.setattr(weather, "forecast", forecast)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "che tempo fa oggi", calls)
    assert calls == [(SHOW, {"name": "none"})]
    await c.ws.close()


async def test_local_dashboard_commands(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    for text, args in [
        ("che ore sono", {"name": "orologio", "seconds": 30}),  # goes with the answer: closes by itself
        ("mostrami l'ora", {"name": "orologio"}),  # asked for by name: stays open
        ("chiudi il meteo", {"name": "none"}), ("mostra il timer", {"name": "timer"}),
    ]:
        await say_and_wait_for_device(c, fakes, text, calls)
        assert calls[-1] == (SHOW, args), text
    await c.ws.close()


@pytest.mark.parametrize("text, tool, args, answer, said", [
    ("set a timer for ten minutes", "self.set_timer", {"seconds": 600}, "ok", "Timer set for 10 minutes."),
    ("set a timer for ten minutes", "self.set_timer", {"seconds": 600},
     "Errore: A timer is already running: 90 seconds left.",
     "A timer is already running, 1 minute and 30 seconds left."),
    ("ferma il timer", "self.cancel_timer", {}, "ok", "Timer cancelled."),
    ("ferma il timer", "self.cancel_timer", {}, "Errore: No timer is running.", "No timer is running."),
    ("ferma il timer", "self.cancel_timer", {}, "Errore: timeout", TEXTS["en"]["generic_error"]),
])
async def test_timer_commands_skip_the_model(url, fakes, monkeypatch, text, tool, args, answer, said):
    calls = []

    async def call(self, name, args):
        calls.append((name, args))
        return answer

    monkeypatch.setattr(McpClient, "call", call)
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, text, [], names=(*BOARD, "self.cancel_timer"))
    assert calls == [(tool.replace(".", "_"), args)]
    assert " ".join(c.sentences()) == said
    await c.ws.close()


async def test_thanks_leaves_the_dashboard_alone(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "grazie", calls)
    assert not any(name == SHOW for name, _ in calls)
    await c.ws.close()


async def test_sleep_closes_the_dashboard_first(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "vai a dormire", calls)
    assert calls == [(SHOW, {"name": "none"}), ("self.go_to_sleep", {})]
    await c.ws.close()


async def test_model_turn_closes_the_dashboard_before_the_model_runs(url, fakes, monkeypatch):
    calls = []

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        calls.append(("model", None))
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "raccontami una storia", calls)
    assert calls[0] == (SHOW, {"name": "none"}) and calls[1] == ("model", None)
    await c.ws.close()


async def test_get_weather_and_show_dashboard_in_one_turn_share_one_forecast(url, fakes, monkeypatch):
    forecasts = []
    monkeypatch.setattr(weather, "forecast", fake_forecast(forecasts))

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        await asyncio.gather(call_tool("get_weather", {}),
                             call_tool("self_show_dashboard", {"name": "meteo", "data": "x", "seconds": 5}))
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "raccontami una storia", calls)
    assert len(forecasts) == 1
    meteo = [args for name, args in calls if name == SHOW and args.get("name") == "meteo"]
    assert len(meteo) == 2
    assert all(json.loads(args["data"])["city"] == "Roma" for args in meteo)
    assert [args.get("seconds") for args in meteo] == [30, None]  # get_weather only goes with the answer
    await c.ws.close()


async def test_model_weather_failure_never_opens_the_meteo_dashboard(url, fakes, monkeypatch):
    async def forecast(*args, **kwargs):
        raise weather.WeatherUnavailable()

    monkeypatch.setattr(weather, "forecast", forecast)
    results = []

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        results.extend(await asyncio.gather(call_tool("get_weather", {}),
                                            call_tool("self_show_dashboard", {"name": "meteo"})))
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "raccontami una storia", calls)
    assert results == ["Errore: meteo non disponibile"] * 2
    assert not any(args.get("name") == "meteo" for _, args in calls)
    await c.ws.close()


async def test_model_sees_show_dashboard_without_data(url, fakes, monkeypatch):
    show = {"name": SHOW, "inputSchema": {"type": "object", "required": ["name", "data"], "properties": {
        "name": {"type": "string", "enum": ["meteo", "orologio", "timer", "none"]},
        "data": {"type": "string"}, "seconds": {"type": "integer"}}}}
    seen = []

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        seen.extend(tools)
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "raccontami una storia", [], names=(show,))
    params = next(t["function"]["parameters"] for t in seen if t["function"]["name"] == "self_show_dashboard")
    assert list(params["properties"]) == ["name"]
    assert seen[-1] == weather.TOOL
    await c.ws.close()


async def test_board_without_the_dashboard_tool_still_answers(url, fakes):
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "chiudi il meteo", [], names=("self.show_face",))
    assert TEXTS["en"]["closed"] in c.sentences()
    await c.ws.close()


async def test_board_that_never_answers_tools_call_still_answers(url, fakes, monkeypatch):
    monkeypatch.setattr(session, "McpClient", lambda send: McpClient(send, timeout=0.2))
    fakes.text = "chiudi il meteo"
    c = await connect(url, mcp=True)
    await c.listen()
    await c.say()
    while True:
        m = await c.recv()
        if isinstance(m, dict) and m["type"] == "mcp" and "id" in m["payload"] \
                and m["payload"]["method"] != "tools/call":
            await device_reply(c, m["payload"], names=BOARD)
        elif isinstance(m, dict) and m.get("state") == "stop":
            break
    assert TEXTS["en"]["closed"] in c.sentences()
    await c.ws.close()


class Registered(session.Session):
    """The board's route registers its session; the test app's route does not, so the test does it here."""

    async def run(self):
        live.register(self.device_id, self)
        try:
            await super().run()
        finally:
            live.unregister(self.device_id, self)


@pytest.fixture
def registered(monkeypatch):
    monkeypatch.setattr(main, "Session", Registered)
    yield
    live._devices.clear()


async def test_text_while_listening_skips_stt(url, fakes, registered):
    fakes.text = "altro"
    c = await connect(url)
    await c.listen()
    await live.session_of("dev").ask("raccontami una storia")
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.until("tts", "stop")
    await c.ws.close()


async def test_text_while_speaking_cuts_and_waits_for_listen_start(url, fakes, registered):
    fakes.seconds = 2
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until_audio()
    await live.session_of("dev").ask("raccontami una storia")
    await c.until("tts", "stop")
    assert "wake" in live._devices["dev"].commands
    await c.listen()
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.ws.close()


async def test_text_while_thinking_replaces_the_turn(url, fakes, registered, monkeypatch):
    gate = asyncio.Event()

    async def slow(audio):
        await gate.wait()
        return "primo"

    monkeypatch.setattr(stt, "transcribe", slow)
    c = await connect(url)
    await c.listen()
    await c.say()
    assert (await c.until("llm"))["emotion"] == "thinking"
    await live.session_of("dev").ask("secondo")
    assert (await c.until("stt"))["text"] == "secondo"
    await c.until("tts", "stop")
    await c.ws.close()


async def test_text_between_turns_waits_for_listen_start(url, fakes, registered):
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until("tts", "stop")
    await asyncio.sleep(0.05)  # the pipeline ends a moment after its last `tts stop`
    await live.session_of("dev").ask("raccontami una storia")
    assert await c.drain(0.2) == []
    await c.listen()
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.ws.close()


async def test_text_with_missing_key_is_answered_by_the_turn(url, fakes, registered, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", None)
    c = await connect(url)
    await live.session_of("dev").ask("raccontami una storia")
    await c.listen()
    assert (await c.until("alert"))["emotion"] == "error"
    await c.until("tts", "stop")
    assert not any(isinstance(m, dict) and m["type"] == "stt" for _, m in c.log)
    await c.ws.close()


async def test_abort_keeps_the_text_for_the_next_listen_start(url, fakes, registered):
    fakes.seconds = 2
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until_audio()
    await live.session_of("dev").ask("raccontami una storia")
    await c.until("tts", "stop")
    await c.send(type="abort")
    await c.until("tts", "stop")
    await c.listen()
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.ws.close()


async def test_manual_mode_takes_the_text_on_its_listen_start(url, fakes, registered):
    c = await connect(url)
    await live.session_of("dev").ask("raccontami una storia")
    await c.listen(mode="manual")
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.until("tts", "stop")
    await c.ws.close()


async def test_realtime_text_cuts_the_answer_without_a_listen_start(url, fakes, registered):
    fakes.seconds = 2
    c = await connect(url)
    await c.listen(mode="realtime")
    await c.say()
    await c.until_audio()
    await live.session_of("dev").ask("raccontami una storia")
    assert (await c.until("stt"))["text"] == "raccontami una storia"
    await c.until("tts", "stop")
    await c.ws.close()


async def test_usage_question_opens_consumi_without_the_model(url, fakes, monkeypatch):
    model_calls = []

    async def run_turn(*args):
        model_calls.append(args)
        return [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "quanto ho speso", calls)
    name, args = calls[-1]
    assert name == SHOW and args["name"] == "consumi" and args["seconds"] == 30
    assert "rows" in json.loads(args["data"])
    assert model_calls == []
    await say_and_wait_for_device(c, fakes, "mostrami i costi", calls)
    assert calls[-1][1]["name"] == "consumi" and "seconds" not in calls[-1][1]
    await c.ws.close()


async def test_model_consumi_gets_the_server_data(url, fakes, monkeypatch):
    results = []

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        results.append(await call_tool("self_show_dashboard", {"name": "consumi", "data": "fake", "seconds": 5}))
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "quanti soldi ho speso con te", calls)
    shown = [args for name, args in calls if name == SHOW and args.get("name") == "consumi"]
    assert len(shown) == 1 and "seconds" not in shown[0]
    assert json.loads(shown[0]["data"])["rows"] and shown[0]["data"] != "fake"
    assert "rows" in json.loads(results[0])
    await c.ws.close()


async def test_usage_is_spoken_when_the_board_fails_to_show_it(url, fakes, monkeypatch):
    async def call(self, name, args):
        return "Errore: display busy"

    monkeypatch.setattr(McpClient, "call", call)
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "quanto ho speso oggi", [])
    assert TEXTS["en"]["usage_no_month"] in " ".join(c.sentences())
    await c.ws.close()


# --- computers: a risky action waits for a yes said by voice

COMP, COMP2 = "6f1c2a3e-2222-4b2c-8d9e-000000000001", "6f1c2a3e-2222-4b2c-8d9e-000000000002"
QUESTION = "Shut down MacBook? Say yes or no."


class Mac:
    """computers.run recorded; the model calls `plan` once, on the next turn only."""

    def __init__(self, monkeypatch):
        self.calls, self.results, self.seen_tools = [], [], []
        self.plan, self.raise_after, self.result, self.online = [], None, {"ok": True}, True
        monkeypatch.setattr(computers, "online", lambda computer_id: self.online)

        async def run(computer_id, action, **args):
            self.calls.append((computer_id, action, args))
            return self.result

        async def run_turn(config, history, text, tools, call_tool, on_usage, language):
            self.seen_tools.append(tools)
            plan, self.plan = self.plan, []
            for name, args in plan:
                self.results.append(await call_tool(name, args))
            if self.raise_after:
                raise self.raise_after
            return [{"role": "user", "content": text}, {"role": "assistant", "content": "Ok."}]

        monkeypatch.setattr(computers, "run", run)
        monkeypatch.setattr(llm, "run_turn", run_turn)


@pytest.fixture
def mac(monkeypatch, fakes):
    return Mac(monkeypatch)


async def pair_mac():
    await db.save_computer(COMP, "MacBook", "h1")


async def turn(c, fakes, text):
    fakes.text = text
    await c.listen()
    await c.say()
    await c.until("tts", "stop")


async def history_has(text):
    return any(m["content"] == text for m in await db.get_history("dev", limit=20))


async def test_risky_action_waits_for_the_yes_and_runs_once(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    assert mac.calls == []
    assert await history_has(QUESTION)
    await c.listen()  # the board's real order: `tts stop`, then `listen start` at once
    await turn(c, fakes, "sì")
    assert mac.calls == [(COMP, "shut_down", {})]
    await turn(c, fakes, "sì")  # a second yes: nothing is pending any more
    assert mac.calls == [(COMP, "shut_down", {})]
    await c.ws.close()


async def test_no_cancels_the_risky_action(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await turn(c, fakes, "no")
    assert mac.calls == []
    assert await history_has("Ok, I won't.")
    await c.ws.close()


async def test_another_sentence_cancels_the_risky_action(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await turn(c, fakes, "che ore sono")
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_empty_transcript_keeps_the_question(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    fakes.text = ""
    await c.listen()
    await c.say()
    assert (await c.until("llm"))["emotion"] == "thinking"
    assert (await c.until("llm"))["emotion"] == "neutral"
    await turn(c, fakes, "sì")
    assert mac.calls == [(COMP, "shut_down", {})]
    await c.ws.close()


async def test_written_yes_does_not_confirm(url, fakes, mac, registered):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await live.session_of("dev").ask("sì")
    await c.listen()
    assert (await c.until("stt"))["text"] == "sì"
    await c.until("tts", "stop")
    assert mac.calls == []
    await c.ws.close()


async def test_expired_question_does_not_confirm(url, fakes, mac, monkeypatch):
    await pair_mac()
    monkeypatch.setattr(session, "CONFIRM_SECONDS", 0)
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_abort_drops_the_question(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await c.send(type="abort")
    await c.drain()
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_new_session_has_no_question(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    await c.ws.close()
    c = await connect(url)
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_model_failure_after_the_tool_call_asks_nothing(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    mac.raise_after = llm.Unreachable()
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    mac.raise_after = None
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_tts_failure_during_the_question_asks_nothing(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    fakes.tts_error = RuntimeError("no voice")
    await turn(c, fakes, "spegni il mac")
    fakes.tts_error = None
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_turn_cancelled_while_the_question_is_spoken_asks_nothing(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    fakes.seconds = 2
    c = await connect(url)
    await c.listen()
    await c.say()
    await c.until_audio()
    await c.listen()  # cancels the question in the middle
    await c.drain()
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_two_risky_actions_one_question_suspend_last(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "restart"}),
                ("control_computer", {"action": "close_app", "app": "Safari"})]
    c = await connect(url)
    await turn(c, fakes, "chiudi Safari e riavvia")
    assert mac.calls == []
    assert await history_has("Restart MacBook and close Safari on MacBook? Say yes or no.")
    assert c.kinds().count("tts:start") == 1
    await turn(c, fakes, "sì")
    assert mac.calls == [(COMP, "close_app", {"app": "Safari"}), (COMP, "restart", {})]
    await c.ws.close()


async def test_default_changed_after_the_question_keeps_the_computer(url, fakes, mac):
    await pair_mac()
    await db.save_computer(COMP2, "Studio", "h2")
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni")
    await db.set_default_computer(COMP2)
    await turn(c, fakes, "sì")
    assert mac.calls == [(COMP, "shut_down", {})]
    await c.ws.close()


async def test_offline_computer_is_an_error_not_a_question(url, fakes, mac):
    await pair_mac()
    mac.online = False
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    assert mac.results == ["Errore: MacBook is not connected."]
    await turn(c, fakes, "sì")
    assert mac.calls == []
    await c.ws.close()


async def test_unknown_computer_name_lists_the_names(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "lock", "computer": "Nope"})]
    c = await connect(url)
    await turn(c, fakes, "blocca il pc")
    assert mac.results[0].startswith("Errore: ") and "MacBook" in mac.results[0]
    assert mac.calls == []
    await c.ws.close()


async def test_safe_action_runs_at_once(url, fakes, mac):
    await pair_mac()
    mac.plan = [("control_computer", {"action": "lock"}), ("control_computer", {"action": "volume_set", "level": 30.0})]
    c = await connect(url)
    await turn(c, fakes, "blocca il mac")
    assert mac.calls == [(COMP, "lock", {}), (COMP, "volume_set", {"level": 30})]
    assert mac.results == ["ok", "ok"]
    await c.ws.close()


async def test_tool_is_only_offered_with_a_paired_computer(url, fakes, mac):
    c = await connect(url)
    await turn(c, fakes, "ciao")
    assert "control_computer" not in [t["function"]["name"] for t in mac.seen_tools[-1]]
    await pair_mac()
    await turn(c, fakes, "ciao")
    names = {t["function"]["name"]: t for t in mac.seen_tools[-1]}
    assert names["control_computer"]["function"]["parameters"]["properties"]["computer"]["enum"] == ["MacBook"]
    await c.ws.close()


async def test_italian_question_and_outcome(url, fakes, mac):
    await db.set_setting("language", "it")
    await pair_mac()
    mac.plan = [("control_computer", {"action": "shut_down"})]
    c = await connect(url)
    await turn(c, fakes, "spegni il mac")
    assert await history_has("Spengo MacBook? Dimmi sì o no.")
    await turn(c, fakes, "sì")
    assert mac.calls == [(COMP, "shut_down", {})]
    assert await history_has("Ho chiesto a MacBook di spegnersi.")
    await c.ws.close()
