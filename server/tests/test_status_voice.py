import json
import time

import pytest

from app import intents, live, llm
from app.texts import TEXTS
from test_session import BOARD, SHOW, connect, fakes, say_and_wait_for_device, url  # noqa: F401 (fixtures)

BOARD_BRIGHT = (*BOARD, "self.screen.set_brightness")


@pytest.fixture(autouse=True)
def forget_device():
    yield
    live._devices.pop("dev", None)


def fresh_report(brightness=80):
    device = live._live("dev")
    device.report = {"brightness": brightness, "battery": 76}
    device.reported_at = time.monotonic()


# 1. Intents: no server.

@pytest.mark.parametrize("text", [
    "show the board status", "board status dashboard", "mostrami lo stato della board",
    "mostrami lo stato della scheda", "dashboard dello stato",
    "Mostrami i consumi.", "apri i consumi", "dashboard dei consumi", "mostrami il consumo di energia della scheda",
    "mostrami i consumi della scheda", "fammi vedere la batteria", "show me the power usage",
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
])
def test_brightness_level(text, level):
    intent = intents.match(text)
    assert intent.kind == "brightness" and intent.level == level


@pytest.mark.parametrize("text", ["luminosità al 101%", "luminosità della luna", "alza la luminosità"])
def test_brightness_not_local(text):
    assert intents.match(text) is None


# 2 to 6: session, with the fake board.

async def test_brightness_command_sets_the_board_and_shows_status(url, fakes, monkeypatch):
    fresh_report()
    model_calls = []

    async def run_turn(*args):
        model_calls.append(args)
        return [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]

    monkeypatch.setattr(llm, "run_turn", run_turn)
    calls = []
    c = await connect(url, mcp=True)
    await say_and_wait_for_device(c, fakes, "luminosità al 50%", calls, names=BOARD_BRIGHT)
    assert calls[0] == ("self.screen.set_brightness", {"brightness": 50})
    name, args = calls[1]
    assert name == SHOW and args["name"] == "stato"
    data = json.loads(args["data"])
    assert data["gauges"][0]["text"] == "50%"
    assert args["seconds"] == 30
    assert model_calls == []
    assert live.snapshot("dev")["brightness"] == 50

    await say_and_wait_for_device(c, fakes, "show the board status", calls, names=BOARD_BRIGHT)
    name, args = calls[-1]
    assert name == SHOW and args["name"] == "stato"
    assert json.loads(args["data"])["gauges"][0]["text"] == "50%"
    assert "seconds" not in args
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
    await say_and_wait_for_device(c, fakes, "make the screen dark", calls, names=BOARD_BRIGHT)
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
    await say_and_wait_for_device(c, fakes, "show me something", calls, names=BOARD_BRIGHT)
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
