"""One WebSocket connection from a board: a single reader loop plus a cancellable pipeline task."""
import asyncio
import copy
import json
import logging
import re
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import WebSocket, WebSocketDisconnect

from app import board_status, computers, db, durations, intents, live, llm, providers, stt, tts, usage, weather
from app.audio import RATE_OUT, EndOfUtterance, OpusDecoder, OpusEncoder
from app.config import DEFAULT_LANGUAGE, get_language, get_llm_config
from app.mcp import McpClient
from app.texts import TEXTS

log = logging.getLogger(__name__)

HELLO_TIMEOUT = 10
IDLE_SECONDS = 10  # listening without a question: close, then only the wake word starts a conversation
IDLE_POLL = 1.0
FRAME_SECONDS = 0.06
VIEW_SECONDS = 30  # a dashboard that only goes with an answer; one asked for by name stays open
LEVEL_TOOLS = {"volume": "self.audio_speaker.set_volume", "brightness": "self.screen.set_brightness"}  # xiaozhi's own tools
LEAD_FRAMES = 5  # the board queue holds 20
NEVER_MS = 3_600_000  # manual mode: silence never ends the utterance, only the 30 s cap does
HISTORY_LIMIT = 6  # messages sent to the model: enough for the follow-up questions, few tokens
MODEL_ERRORS = (llm.GenericError, llm.RejectedKey, llm.RateLimited, llm.Unreachable)
# Kept in memory per device, so a new connection still shows the last model failure until one answer works.
LAST_MODEL_ERROR: dict[str, llm.LLMError] = {}
CONFIRM_SECONDS = 20  # a risky action waits this long for a yes or no, from the end of its question
LAST_ACTIONS = ("suspend", "restart", "shut_down")  # they cut off the others, so they run last
ERROR_TEXTS = {"offline": "computer_offline", "timeout": "computer_timeout", "app_not_open": "app_not_open",
               "app_not_found": "app_not_found", "nothing_playing": "nothing_playing", "no_permission": "no_permission"}


class Session:
    def __init__(self, ws: WebSocket, device_id: str):
        self.ws = ws
        self.device_id = device_id
        self.session_id = str(uuid.uuid4())
        self.mode = "auto"
        self.listening = False
        self.eou: EndOfUtterance | None = None
        self.listen_since = 0.0
        self.decoder = OpusDecoder()
        self.encoder = OpusEncoder()
        self.send_lock = asyncio.Lock()
        self.turn_lock = asyncio.Lock()  # listen start, abort and ask: one at a time
        self.heard_listen_start = False
        self.pipeline: asyncio.Task | None = None
        self.mcp: McpClient | None = None
        self.mcp_task: asyncio.Task | None = None
        self.error: llm.LLMError | None = LAST_MODEL_ERROR.get(device_id)
        self.said_missing_key = False
        self.language = DEFAULT_LANGUAGE
        self.tts_open = False
        self.stops = 0
        self.turn: dict = {}
        self.pending: tuple[list[dict], float] | None = None  # risky actions asked, and when the question ended

    # --- sending

    async def _send(self, method, data) -> None:
        async with self.send_lock:
            try:
                await method(data)
            except (WebSocketDisconnect, RuntimeError, OSError):
                pass  # the reader sees the disconnect and cleans up

    async def send_json(self, message: dict) -> None:
        message["session_id"] = self.session_id
        await self._send(self.ws.send_text, json.dumps(message, ensure_ascii=False))

    def _text(self, key: str) -> str:
        return TEXTS[self.language][key]

    async def send_alert(self) -> None:
        await self.send_json({
            "type": "alert", "status": self._text("alert_status"),
            "message": self._text(self.error.code), "emotion": "error",
        })

    async def _stop_tts(self) -> None:
        await self.send_json({"type": "tts", "state": "stop"})
        self.tts_open = False
        self.stops += 1
        # In realtime the board keeps streaming and sends no new `listen start`.
        if self.mode == "realtime":
            self.listen()

    # --- lifecycle

    async def run(self) -> None:
        watchdog = None
        try:
            try:
                hello = await asyncio.wait_for(self._wait_hello(), HELLO_TIMEOUT)
            except TimeoutError:
                await self.ws.close()
                return
            await self.send_json({
                "type": "hello",
                "transport": "websocket",
                "audio_params": {"format": "opus", "sample_rate": RATE_OUT, "channels": 1, "frame_duration": 60},
            })
            features = hello.get("features")
            if isinstance(features, dict) and features.get("mcp"):
                self.mcp = McpClient(lambda payload: self.send_json({"type": "mcp", "payload": payload}))
                self.mcp_task = asyncio.create_task(self._start_mcp())
            watchdog = asyncio.create_task(self._watch_idle())
            while True:
                message = await self._receive()
                if message.get("bytes") is not None:
                    await self._on_audio(message["bytes"])
                else:
                    await self._on_text(message.get("text"))
        except WebSocketDisconnect:
            pass
        finally:
            tasks = [t for t in (watchdog, self.mcp_task, self.pipeline) if t]
            for t in tasks:
                t.cancel()
            if self.mcp:
                self.mcp.close()
            if tasks:
                await asyncio.wait(tasks)

    async def _receive(self) -> dict:
        message = await self.ws.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message.get("code", 1000))
        return message

    async def _wait_hello(self) -> dict:
        while True:
            data = self._parse((await self._receive()).get("text"))
            if data and data.get("type") == "hello":
                return data

    @staticmethod
    def _parse(text: str | None) -> dict | None:
        try:
            data = json.loads(text or "")
        except json.JSONDecodeError:
            data = None
        if not isinstance(data, dict):
            log.warning("ignored malformed message")
            return None
        return data

    async def _start_mcp(self) -> None:
        try:
            await self.mcp.start()
        except Exception as e:  # McpError, TimeoutError, or a malformed tool list
            log.warning("device tools unavailable: %s", type(e).__name__)

    async def _watch_idle(self) -> None:
        while True:
            await asyncio.sleep(IDLE_POLL)
            busy = self.pipeline is not None and not self.pipeline.done()
            if (self.listening and not busy and not self.eou.speech_started
                    and time.monotonic() - self.listen_since > IDLE_SECONDS):
                log.info("device=%s idle, closing", self.device_id)
                # The board never answers the close, which then takes 20 s: a new text must not reach this session.
                live.unregister(self.device_id, self)
                await self.ws.close()
                return

    # --- incoming

    def listen(self) -> None:
        # A new instance rather than reset(): the silence threshold depends on the mode.
        self.eou = EndOfUtterance(silence_ms=NEVER_MS) if self.mode == "manual" else EndOfUtterance()
        self.listen_since = time.monotonic()
        self.listening = True

    async def _on_text(self, text: str | None) -> None:
        data = self._parse(text)
        if data is None:
            return
        kind, state = data.get("type"), data.get("state")
        if kind == "mcp":
            if self.mcp:
                self.mcp.handle(data.get("payload"))
        elif kind == "listen" and state == "start":
            await self._on_listen_start(data.get("mode"))
        elif kind == "listen" and state == "stop":
            if self.mode == "manual" and self.listening:
                self._end_utterance()
        elif kind == "listen" and state == "detect":
            log.info("device=%s wake word detected", self.device_id)
        elif kind == "abort":
            async with self.turn_lock:
                stops = self.stops
                await self._cancel_pipeline()
                self.pending = None  # after the cancel: the question may end meanwhile. BOOT and the wake word look the same
                if self.stops == stops:  # exactly one `tts stop` per abort
                    await self._stop_tts()
        else:
            log.warning("ignored message type=%r state=%r", kind, state)

    async def _on_listen_start(self, mode: str | None) -> None:
        async with self.turn_lock:
            self.heard_listen_start = True
            await self._cancel_pipeline()
            self.language = await get_language()
            self.mode = mode if mode in ("auto", "manual", "realtime") else "auto"
            self.listen()
            try:
                missing = not (await get_llm_config()).api_key
            except Exception:
                log.exception("cannot read the LLM configuration")  # the turn itself will report it
                missing = None
            else:
                if missing:
                    self.error = llm.MissingKey()
                elif isinstance(self.error, llm.MissingKey):
                    self.error = None
                if self.error:
                    await self.send_alert()
            text = live.take_text(self.device_id)
            if text:  # a text written on the web page answers this listen start; the turn says a missing key
                self.listening = False
                self.pipeline = asyncio.create_task(self._run_turn(text=text))
                return
            if missing and not self.said_missing_key:
                self.said_missing_key = True
                self.listening = False  # the board stops recording while it speaks
                self.pipeline = asyncio.create_task(self._speak(self._text(self.error.code)))

    async def ask(self, text: str) -> None:
        """A written question: it skips speech recognition only. Never waits for the turn itself."""
        async with self.turn_lock:
            running = self.pipeline is not None and not self.pipeline.done()
            if (self.mode == "realtime" and self.heard_listen_start) or self.listening or (
                    running and not self.tts_open):
                await self._cancel_pipeline()
                self.listening = False
                self.pipeline = asyncio.create_task(self._run_turn(text=text))
                return
            # Speaking, or the board is between two turns: the board takes the text on its next `listen start`.
            live.put_text(self.device_id, text)  # before the cancel: its `listen start` must find it
            await self._cancel_pipeline()  # cuts the answer, the board answers with `listen start`
            live.queue(self.device_id, {"wake": True})  # the board wakes only if it is idle

    async def _on_audio(self, packet: bytes) -> None:
        if not self.listening:
            return
        eou = self.eou
        ended = await asyncio.to_thread(lambda: eou.feed(self.decoder.decode(packet)))
        if ended and self.listening and eou is self.eou:
            self._end_utterance()

    def _end_utterance(self) -> None:
        self.listening = False
        self.pipeline = asyncio.create_task(self._run_turn(self.eou.audio))

    async def _cancel_pipeline(self) -> None:
        if self.pipeline and not self.pipeline.done():
            self.pipeline.cancel()
            await asyncio.wait([self.pipeline])
        if self.tts_open:  # cancelled before its own `finally` could send it
            await self._stop_tts()

    # --- pipeline

    async def _run_turn(self, audio=None, text=None) -> None:
        self.turn = {"end": time.monotonic()}
        await self.send_json({"type": "llm", "emotion": "thinking"})
        try:
            await self._answer(audio, text)
        except llm.LLMError as err:
            await self._fail(err)
        except Exception:
            log.exception("pipeline failed")
            await self._fail(llm.GenericError())
        finally:
            if task := self.turn.get("forecast"):
                task.cancel()
            first = self.turn.get("first_audio")
            log.info("device=%s stt=%.2fs llm=%.2fs first_audio=%s", self.device_id,
                     self.turn.get("stt", 0), self.turn.get("llm", 0),
                     f"{first - self.turn['end']:.2f}s" if first else "-")

    async def _fail(self, err: llm.LLMError) -> None:
        self.error = err
        if isinstance(err, MODEL_ERRORS):
            LAST_MODEL_ERROR[self.device_id] = err
        await self.send_alert()
        if isinstance(err, llm.MissingKey):
            if self.said_missing_key:
                # Nothing is spoken, so the board is still listening.
                if self.mode != "manual":
                    self.listen()
                return
            self.said_missing_key = True
        await self._speak(self._text(err.code))

    async def _answer(self, audio=None, text=None) -> None:
        self.language = await get_language()
        if self.pending and self.pending[1] <= time.monotonic():
            self.pending = None  # too late to answer the question
        from_voice = text is None
        if from_voice:
            started = time.monotonic()
            text = await stt.transcribe(audio)
            self.turn["stt"] = time.monotonic() - started
        if not text:  # a noise: a pending question stays
            await self.send_json({"type": "llm", "emotion": "neutral"})
            if self.mode != "manual":
                since = self.listen_since
                self.listen()  # the board is still listening and will not ask again
                self.listen_since = since  # a noise is not a question: it must not keep the conversation open
            return
        pending, self.pending = self.pending, None  # any words end the question, a written text never confirms
        if pending and from_voice and (answer := intents.answer(text)) is not None:
            await self._confirm(pending[0], answer, text)
            return
        self.turn["computers"] = await db.list_computers()
        intent = intents.match(text, computers=[c["name"] for c in self.turn["computers"]])
        if intent:
            await self.send_json({"type": "stt", "text": text})
            await self._answer_locally(text, intent)
            return
        await self._show("none")  # another question closes the dashboard
        config = await get_llm_config()
        if not config.api_key:
            raise llm.MissingKey()
        await self.send_json({"type": "stt", "text": text})
        tools = self._model_tools()

        async def call_tool(name: str, args: dict) -> str:
            if name == "control_computer":
                return await self._control_computer(args)
            is_show = self.mcp is not None and name == self.mcp.find("self.show_dashboard")
            if name == "get_weather" or (is_show and args.get("name") == "meteo"):
                try:
                    data = await self._forecast()
                except weather.WeatherUnavailable:
                    return "Errore: meteo non disponibile"
                shown = await self._show("meteo", weather.board_data(data, self.language), None if is_show else VIEW_SECONDS)
                return shown if is_show else json.dumps(data, ensure_ascii=False)
            if is_show and args.get("name") == "consumi":
                table = usage.board_data(await self._usage_summary(), self.language)
                await self._show("consumi", table, None)
                return json.dumps(table, ensure_ascii=False)  # whatever the board said: the numbers are these
            if self.mcp is None:
                return "Errore: strumento sconosciuto"
            if is_show:
                args.pop("data", None)
                args.pop("seconds", None)
            if is_show and args.get("name") == "stato":
                report = live.snapshot(self.device_id)
                if report is None:
                    return "Errore: stato della scheda non disponibile"
                data = board_status.board_data(report, self.language)
                shown = await self._show("stato", data)
                if shown.startswith("Errore"):
                    return shown
                return json.dumps({g["label"]: g["text"] for g in data["gauges"]}, ensure_ascii=False)
            for level, tool in LEVEL_TOOLS.items():
                if name == self.mcp.find(tool) and isinstance(args.get(level), (int, float)):
                    return await self._set_level(level, max(int(args[level]), intents.MIN_LEVEL if level == "brightness" else 0))
            return await self.mcp.call(name, args)

        async def on_usage(spent: llm.Usage) -> None:
            await db.add_usage(
                config.model, providers.normalize_url(config.base_url),
                spent.prompt_tokens, spent.completion_tokens, spent.remaining_requests, spent.limit_requests,
            )

        started = time.monotonic()
        history = await db.get_history(self.device_id, limit=HISTORY_LIMIT)
        new = await llm.run_turn(config, history, text, tools, call_tool, on_usage, self.language)
        self.turn["llm"] = time.monotonic() - started
        risky = self.turn.get("risky")
        if risky:  # the model's sentence is replaced: it must not say the action is done
            new[-1]["content"] = self._question(risky)
        await db.add_messages(self.device_id, new, source="ai")
        self.error = None
        LAST_MODEL_ERROR.pop(self.device_id, None)
        if risky:
            await self._speak(new[-1]["content"], then=lambda: self._set_pending(risky))
        else:
            await self._speak(new[-1]["content"])

    # --- computers

    async def _control_computer(self, args: dict) -> str:
        listed = self.turn.get("computers", [])
        names = [c["name"] for c in listed]
        action = args.get("action")
        if action not in computers.ACTIONS:
            return "Errore: azione sconosciuta"
        named = args.get("computer")
        if named is None:
            target = next((c for c in listed if c["is_default"]), listed[0] if listed else None)
        else:
            target = next((c for c in listed if isinstance(named, str) and c["name"].casefold() == named.casefold()), None)
            if target is None:
                return "Errore: computer sconosciuto, disponibili: " + json.dumps(names, ensure_ascii=False)
        if target is None:
            return "Errore: nessun computer abbinato"
        app = level = None
        if action in ("open_app", "close_app"):
            raw = args.get("app")
            if not isinstance(raw, str) or not raw.strip():
                return "Errore: manca il nome dell'app"
            app = raw.strip()[:64]
        elif action == "volume_set":
            level = args.get("level")
            if isinstance(level, float) and level.is_integer():
                level = int(level)
            if type(level) is not int or not 0 <= level <= 100:  # bool is refused: it is an int in Python
                return "Errore: livello non valido, da 0 a 100"
        if not computers.online(target["id"]):
            return "Errore: " + self._text("computer_offline").format(computer=target["name"])
        item = {"computer": target["id"], "name": target["name"], "action": action, "app": app}
        if action in computers.RISKY:
            risky = self.turn.setdefault("risky", [])
            if item not in risky:
                risky.append(item)
            return "Asking the user to confirm by voice. Do not say it is done."
        kwargs = {}
        if app is not None:
            kwargs["app"] = app
        if level is not None:
            kwargs["level"] = level
        result = await computers.run(target["id"], action, **kwargs)
        if result.get("ok"):
            return "ok"
        sentence = "Errore: " + self._outcome(result, target["name"], app)
        if result.get("similar"):
            sentence += " Similar names: " + json.dumps(result["similar"], ensure_ascii=False)
        return sentence

    def _outcome(self, result: dict, name: str, app: str | None) -> str:
        return self._text(ERROR_TEXTS.get(result.get("error"), "generic_error")).format(computer=name, app=app or "")

    def _question(self, actions: list[dict]) -> str:
        phrases = [self._text("ask_" + a["action"]).format(app=a["app"], computer=a["name"]) for a in actions]
        joined = self._text("ask_join").join(phrases)
        return f"{joined[:1].upper()}{joined[1:]}? {self._text('ask_end')}"

    def _set_pending(self, actions: list[dict]) -> None:
        self.pending = (list(actions), time.monotonic() + CONFIRM_SECONDS)

    async def _confirm(self, actions: list[dict], yes: bool, text: str) -> None:
        await self.send_json({"type": "stt", "text": text})
        if yes:
            replies = []
            for item in sorted(actions, key=lambda a: a["action"] in LAST_ACTIONS):
                kwargs = {"app": item["app"]} if item["app"] is not None else {}
                result = await computers.run(item["computer"], item["action"], **kwargs)
                if result.get("ok"):
                    replies.append(self._text("done_" + item["action"]).format(app=item["app"], computer=item["name"]))
                else:
                    replies.append(self._outcome(result, item["name"], item["app"]))
            reply = " ".join(replies)
        else:
            reply = self._text("cancelled")
        await db.add_messages(self.device_id, [
            {"role": "user", "content": text}, {"role": "assistant", "content": reply},
        ], source="local")
        await self._speak(reply)

    async def _weather_reply(self, intent: intents.Intent) -> str:
        if intent.day == intents.UNSUPPORTED_DAY:
            await self._show("none")
            return self._text("weather_days")
        try:
            saved = await weather.location()
            if intent.city is None or intent.city.casefold() == saved[0].casefold():
                found = saved
            else:
                found = await weather.geocode(intent.city)
                if found is None:
                    await self._show("none")
                    return self._text("weather_city").format(city=intent.city)
            city, lat, lon = found
            data = await weather.forecast(city, lat, lon, intent.day)
        except Exception:  # network, bad body: the same local sentence for any of them
            log.warning("weather lookup failed", exc_info=True)
            await self._show("none")
            return self._text("weather_error")
        await self._show("meteo", weather.board_data(data, self.language, intent.day),
                         None if intent.by_name else VIEW_SECONDS)
        values = dict(
            city=data["citta"], cond=data["condizione_en" if self.language == "en" else "condizione"],
            max=data["massima"], min=data["minima"], rain=data["probabilita_pioggia"],
        )
        if intent.day == 1:
            return self._text("weather_tomorrow").format(**values)
        if intent.day:
            day = weather.day_name(intent.day, self.language).split("/")[0]  # "Wednesday 30": the month is not spoken
            return self._text("weather_day").format(day=day, **values)
        return self._text("weather").format(temp=data["temperatura"], **values)

    async def _answer_locally(self, text: str, intent: intents.Intent) -> None:
        reply = await self._local_reply(intent)
        await db.add_messages(self.device_id, [
            {"role": "user", "content": text}, {"role": "assistant", "content": reply},
        ], source="local")
        if not isinstance(self.error, MODEL_ERRORS):  # a model error stays until a model answer works
            self.error = None
        await self._speak(reply)

    async def _local_reply(self, intent: intents.Intent) -> str:
        if intent.kind == "time":
            await self._show("orologio", seconds=None if intent.by_name else VIEW_SECONDS)
            return self._text("time").format(time=f"{datetime.now(ZoneInfo('Europe/Rome')):%H:%M}")
        if intent.kind == "weather":
            return await self._weather_reply(intent)
        if intent.kind == "usage":
            summary = await self._usage_summary()
            await self._show("consumi", usage.board_data(summary, self.language), None if intent.by_name else VIEW_SECONDS)
            return usage.sentence(summary, self.language)
        if intent.kind == "timer":
            out = await self._show("timer")
            return self._text("no_timer" if out.startswith("Errore") else "timer_shown")
        if intent.kind in ("set_timer", "cancel_timer"):
            return await self._timer_reply(intent)
        if intent.kind == "status":
            return await self._status_reply(intent)
        if intent.kind in LEVEL_TOOLS:
            return await self._level_reply(intent)
        if intent.kind == "close":
            await self._show("none")
            return self._text("closed")
        if intent.kind in ("sleep", "face"):
            await self._show("none")
        if self.mcp_task:
            await asyncio.wait([self.mcp_task])
        name = "self.go_to_sleep" if intent.kind in ("sleep", "thanks") else "self.show_face"
        args = {} if intent.kind in ("sleep", "thanks") else {"emotion": intent.emotion}
        tool = self.mcp.find(name) if self.mcp else None
        if tool is None:
            return self._text("no_face_tool") if intent.kind == "face" else self._text(self._farewell(intent.kind))
        out = await self.mcp.call(tool, args)
        if out.startswith("Errore"):
            return self._text("generic_error")
        return self._text(self._farewell(intent.kind))

    async def _usage_summary(self) -> dict:
        config = await get_llm_config()
        data = await db.get_usage(config.model, config.base_url)
        return providers.summarize_usage(data["rows"], data["today"])

    async def _show(self, name: str, data: dict | None = None, seconds: int | None = None) -> str:
        """Open a dashboard on the board, "none" closes it, `seconds` closes it later. The spoken answer never depends on the result."""
        args = {"name": name}
        if data is not None:
            args["data"] = json.dumps(data, ensure_ascii=False)
        if seconds is not None:
            args["seconds"] = seconds
        out = await self._call_board("self.show_dashboard", args)
        if out.startswith("Errore"):
            log.warning("device=%s dashboard %s not shown", self.device_id, name)
        return out

    async def _call_board(self, name: str, args: dict) -> str:
        if self.mcp_task:
            await asyncio.wait([self.mcp_task])  # wait() never cancels the awaited task
        tool = self.mcp.find(name) if self.mcp else None
        return await self.mcp.call(tool, args) if tool else "Errore: strumento sconosciuto"

    async def _timer_reply(self, intent: intents.Intent) -> str:
        if intent.kind == "cancel_timer":
            out = await self._call_board("self.cancel_timer", {})
            done = self._text("timer_cancelled")
        else:
            out = await self._call_board("self.set_timer", {"seconds": intent.seconds})
            done = self._text("timer_set").format(length=durations.say(intent.seconds, self.language))
        if not out.startswith("Errore"):
            return done
        if "No timer" in out:  # the board's own words
            return self._text("no_timer")
        if left := re.search(r"already running: (\d+)", out):
            return self._text("timer_running").format(length=durations.say(int(left[1]), self.language))
        return self._text("generic_error")

    async def _status_reply(self, intent: intents.Intent) -> str:
        report = live.snapshot(self.device_id)
        if report is None:
            await self._show("none")
        else:
            await self._show("stato", board_status.board_data(report, self.language),
                             None if intent.by_name else VIEW_SECONDS)
        return board_status.sentence(report, self.language)

    async def _set_level(self, name: str, level: int) -> str:
        out = await self._call_board(LEVEL_TOOLS[name], {name: level})
        if not out.startswith("Errore") and level <= 100:
            live.set_level(self.device_id, name, level)
        return out

    async def _level_reply(self, intent: intents.Intent) -> str:
        level = intent.level
        if intent.step:
            report = live.snapshot(self.device_id)
            if report is None:
                return self._text("status_unknown")
            now = report[intent.kind]
            level = max(min(now, intents.MIN_LEVEL), min(now + intent.step, 100))  # down stops at MIN_LEVEL, or stays below it
        if (await self._set_level(intent.kind, level)).startswith("Errore"):
            return self._text("generic_error")
        return self._text(f"{intent.kind}_set").format(level=level)

    async def _forecast(self) -> dict:
        # One request for each turn: the model can call get_weather and show_dashboard together.
        if "forecast" not in self.turn:
            self.turn["forecast"] = asyncio.create_task(weather.saved_forecast())
        return await self.turn["forecast"]

    def _model_tools(self) -> list[dict]:
        """The tools the model sees. Only the server fills `data` and `seconds` of show_dashboard, so the model does not see them."""
        tools = copy.deepcopy(self.mcp.tools) if self.mcp else []
        show = self.mcp.find("self.show_dashboard") if self.mcp else None
        for tool in tools:
            if tool["function"]["name"] == show:
                tool["function"]["parameters"].get("properties", {}).pop("data", None)
                tool["function"]["parameters"].get("properties", {}).pop("seconds", None)
        if names := [c["name"] for c in self.turn.get("computers", [])]:
            tools.append(computers.tool(names))
        return [*tools, weather.TOOL]

    @staticmethod
    def _farewell(kind: str) -> str:
        return {"sleep": "goodnight", "thanks": "welcome"}.get(kind, "face")

    async def _speak(self, text: str, then=None) -> None:
        """`then` runs once the whole text was played, before `tts stop`: the board answers that with `listen start`."""
        clock = {"start": None, "frames": 0}
        try:
            self.tts_open = True
            await self.send_json({"type": "tts", "state": "start"})
            played = False
            try:
                await self._play(text, clock)
                played = True
            except Exception:
                # Same tts bracket: after a `tts stop` the board would cut the phrase with a new `listen start`.
                log.exception("speech synthesis failed")
                self.error = llm.GenericError()
                await self.send_alert()
                await self._play(self._text("generic_error"), clock)
            if clock["start"] is not None:
                # Stop only once the board has played everything.
                await asyncio.sleep(clock["start"] + clock["frames"] * FRAME_SECONDS - time.monotonic())
            if played and then:
                then()
        except Exception:
            log.exception("speech failed")
        finally:
            if self.tts_open:
                await self._stop_tts()

    async def _play(self, text: str, clock: dict) -> None:
        # Split before cleaning: clean() drops the newlines that separate sentences.
        sentences = [c for s in tts.split_sentences(text) if (c := tts.clean(s))] or [self._text("fallback")]
        upcoming = asyncio.create_task(tts.synthesize(sentences[0], self.language))
        try:
            for i, sentence in enumerate(sentences):
                pcm = await upcoming
                if i == 0:  # between sentences the silence is the natural pause
                    pcm = tts.trim_start(pcm)
                if i + 1 < len(sentences):
                    upcoming = asyncio.create_task(tts.synthesize(sentences[i + 1], self.language))
                packets = await asyncio.to_thread(self.encoder.encode, pcm)
                await self.send_json({"type": "tts", "state": "sentence_start", "text": sentence})
                for packet in packets:
                    await self._send_frame(packet, clock)
        finally:
            upcoming.cancel()

    async def _send_frame(self, packet: bytes, clock: dict) -> None:
        n, now = clock["frames"], time.monotonic()
        # First frame, or the board ran dry: re-base so that at most LEAD_FRAMES go out at once.
        if clock["start"] is None or now > clock["start"] + n * FRAME_SECONDS:
            clock["start"] = now - n * FRAME_SECONDS
        delay = clock["start"] + (n - LEAD_FRAMES + 1) * FRAME_SECONDS - now
        if delay > 0:
            await asyncio.sleep(delay)
        await self._send(self.ws.send_bytes, packet)
        self.turn.setdefault("first_audio", time.monotonic())
        clock["frames"] = n + 1
