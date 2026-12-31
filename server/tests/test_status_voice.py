import json
import time

import pytest

from app import intents, live, llm
from app.texts import TEXTS
from test_session import BOARD, SHOW, connect, fakes, say_and_wait_for_device, url  # noqa: F401 (fixtures)

VOLUME = "self.audio_speaker.set_volume"
BOARD_LEVELS = (*BOARD, "self.screen.set_brightness", VOLUME)


@pytest.fixture(autouse=True)
def forget_device():
    yield
    live._devices.pop("dev", None)


def fresh_report(brightness=80, volume=70):
    device = live._live("dev")
    device.report = {"volume": volume, "brightness": brightness, "battery": 76}
    device.reported_at = time.monotonic()


# 1. Intents: no server.

@pytest.mark.parametrize("text", [
    "show the board status", "board status dashboard", "mostrami lo stato della board",
    "mostrami lo stato della scheda", "dashboard dello stato",
    "Mostrami i consumi.", "apri i consumi", "dashboard dei consumi", "mostrami il consumo di energia della scheda",
    "Dei, mostrami lo stato della scheda.", "mostrami i consumi della scheda", "fammi vedere la batteria", "show me the power usage",
])
def test_status_by_name(text):
    intent = intents.match(text)
    assert intent.kind == "status" and intent.by_name is True


@pytest.mark.parametrize("text", [
    "how much battery is left", "how is the board doing", "quanta batteria hai", "come sta la board",
    "Quanta energia consuma la scheda?", "Quanto sta consumando la scheda?", "la scheda quanto consuma", "quanto consumi",
    "quanta corrente stai usando adesso", "quanti watt consuma la board", "qual è il consumo della scheda",
    "How much power is the board using?", "how much energy does the board use", "how many watts are you using right now",
])
def test_status_question(text):
    intent = intents.match(text)
    assert intent.kind == "status" and intent.by_name is False


@pytest.mark.parametrize("text", ["quanta energia consuma un frigorifero", "quanto costa la scheda", "how much power does a fridge use"])
def test_status_not_local(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text", [
    "mostrami i consumi dell'ai", "quanto consuma l'ai", "quanti token consumi", "quanto costi", "quanto ho speso oggi",
])
def test_ai_and_money_stay_ai_usage(text):
    assert intents.match(text).kind == "usage"


@pytest.mark.parametrize("text", ["close the board status", "chiudi lo stato"])
def test_status_close(text):
    assert intents.match(text).kind == "close"


@pytest.mark.parametrize("text, level", [
    ("brightness at 50 percent", 50),
    ("set the brightness to 50", 50),
    ("maximum brightness", 100),
    ("minimum brightness", 10),
    ("luminosità al 50%", 50),
    ("Luminosità al 50 per cento.", 50),
    ("metti la luminosità a 50", 50),
    ("luminosità al massimo", 100),
    ("luminosità al minimo", 10),
    ("luminosità al 5%", 10),
    ("luminosità al 100%", 100),
    ("Degis. Luminosità all'80%.", 80), ("luminosità all'ottanta per cento", 80), ("la luminosità a venticinque", 25),
])
def test_brightness_level(text, level):
    intent = intents.match(text)
    assert intent.kind == "brightness" and intent.level == level


@pytest.mark.parametrize("text", ["luminosità al 101%", "luminosità della luna", "volume al 150", "alza il volume di 20", "volume a casa", "volume a", "il volume di un cubo", "abbassa la voce del film"])
def test_level_not_local(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text, level", [
    ("volume at 50", 50), ("set the volume to 50 percent", 50), ("maximum volume", 100), ("minimum volume", 10),
    ("volume to the max", 100), ("volume al 50%", 50), ("metti il volume a 50 per cento", 50), ("volume al massimo", 100),
    ("volume al minimo", 10), ("volume a 0", 0), ("volume al 5", 5),
    ("Il volume al sessanta percianto.", 60), ("volume a zero", 0), ("volume al cento per cento", 100), ("Metti il volume al centro.", 100),
    ("the volume to fifty five percent", 55), ("volume to one hundred", 100), ("Davis volume al 30", 30),
])
def test_volume_level(text, level):
    intent = intents.match(text)
    assert intent.kind == "volume" and intent.level == level and intent.step is None


@pytest.mark.parametrize("text, kind, step", [
    ("volume up", "volume", 10), ("turn down the volume", "volume", -10), ("turn the volume up", "volume", 10),
    ("raise the brightness", "brightness", 10), ("lower the volume", "volume", -10),
    ("increase the volume", "volume", 10), ("decrease the brightness", "brightness", -10),
    ("Alza il volume.", "volume", 10), ("abbassa il volume per favore", "volume", -10),
    ("Dei, alza il volume", "volume", 10), ("Aumento il volume.", "volume", 10), ("abbasso il volume", "volume", -10), ("aumenta la luminosità", "brightness", 10), ("diminuisci la luminosità", "brightness", -10),
])
def test_level_step(text, kind, step):
    intent = intents.match(text)
    assert intent.kind == kind and intent.step == step and intent.level is None


# 2 to 6: session, with the fake board.

async def test_brightness_command_sets_the_board_and_opens_nothing(url, fakes):
    fresh_report()
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "luminosità al 50%", calls, names=BOARD_LEVELS)
    assert calls == [("self.screen.set_brightness", {"brightness": 50})]  # the board shows its slider by itself
    assert live.snapshot("dev")["brightness"] == 50

    await say_and_wait_for_device(c, fakes, "show the board status", calls, names=BOARD_LEVELS)
    name, args = calls[-1]
    assert name == SHOW and args["name"] == "stato"
    assert json.loads(args["data"])["gauges"][0]["text"] == "50%"
    assert "seconds" not in args
    await c.ws.close()


async def test_volume_up_twice_starts_from_the_new_value(url, fakes):
    fresh_report(volume=50)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "alza il volume", calls, names=BOARD_LEVELS)
    await say_and_wait_for_device(c, fakes, "volume up", calls, names=BOARD_LEVELS)
    assert calls == [(VOLUME, {"volume": 60}), (VOLUME, {"volume": 70})]
    assert TEXTS["en"]["volume_set"].format(level=70) in " ".join(c.sentences())
    await c.ws.close()


@pytest.mark.parametrize("text, now, level", [
    ("volume up", 95, 100), ("volume up", 0, 10), ("volume down", 15, 10), ("volume down", 5, 5), ("volume a 0", 50, 0),
])
async def test_volume_limits(url, fakes, text, now, level):
    fresh_report(volume=now)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, text, calls, names=BOARD_LEVELS)
    assert calls == [(VOLUME, {"volume": level})]
    assert live.snapshot("dev")["volume"] == level
    await c.ws.close()


async def test_step_without_report(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "volume down", calls, names=BOARD_LEVELS)
    assert calls == []
    assert TEXTS["en"]["status_unknown"] in " ".join(c.sentences())
    await c.ws.close()


async def test_model_volume_call_updates_the_report(url, fakes, monkeypatch):
    fresh_report()

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        await call_tool("self_audio_speaker_set_volume", {"volume": 0})
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "mute yourself", calls, names=BOARD_LEVELS)
    assert (VOLUME, {"volume": 0}) in calls
    assert live.snapshot("dev")["volume"] == 0
    await c.ws.close()


async def test_how_is_the_board_doing_without_report(url, fakes):
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "how is the board doing", calls, names=BOARD)
    assert calls[0] == (SHOW, {"name": "none"})
    assert TEXTS["en"]["status_unknown"] in " ".join(c.sentences())
    await c.ws.close()


async def test_model_brightness_call_is_clamped_to_minimum(url, fakes, monkeypatch):
    fresh_report()

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        await call_tool("self_screen_set_brightness", {"brightness": 0})
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "make the screen dark", calls, names=BOARD_LEVELS)
    assert ("self.screen.set_brightness", {"brightness": 10}) in calls
    assert live.snapshot("dev")["brightness"] == 10
    await c.ws.close()


async def test_model_show_status_gets_server_data(url, fakes, monkeypatch):
    fresh_report()
    returned = {}

    async def run_turn(config, history, text, tools, call_tool, on_usage, language):
        returned["text"] = await call_tool("self_show_dashboard", {"name": "stato", "data": "x"})
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "ok"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "show me something", calls, names=BOARD_LEVELS)
    shown = [args for name, args in calls if name == SHOW and args.get("name") == "stato"]
    assert len(shown) == 1
    sent = json.loads(shown[0]["data"])
    assert sent != "x" and sent["gauges"]
    assert sent["title"] == "Board status"
    assert json.loads(returned["text"]) == {"Brightness": "80%", "Battery": "76%", "Power": "~0.6 W"}
    await c.ws.close()


async def test_brightness_without_board_tool_is_a_generic_error(url, fakes):
    fresh_report()
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "luminosità al 50%", calls, names=BOARD)
    assert TEXTS["en"]["generic_error"] in " ".join(c.sentences())
    assert live.snapshot("dev")["brightness"] == 80
    await c.ws.close()
