from app import board_status


def test_power_estimate():
    assert f"{board_status.power(10):.1f}" == "0.3"
    assert f"{board_status.power(50):.1f}" == "0.5"
    assert f"{board_status.power(100):.1f}" == "0.7"


def test_board_data():
    assert board_status.board_data({"brightness": 80, "battery": 76}, "en") == {
        "title": "Board status",
        "gauges": [
            {"label": "Brightness", "text": "80%", "percent": 80},
            {"label": "Battery", "text": "76%", "percent": 76, "level": "good"},
            {"label": "Power", "text": "~0.6 W", "percent": 89},
        ],
    }


def battery_gauge(battery):
    return board_status.board_data({"brightness": 80, "battery": battery}, "en")["gauges"][1]


def test_battery_levels():
    assert battery_gauge(15)["level"] == "critical"
    assert battery_gauge(16)["level"] == "low"
    assert battery_gauge(35)["level"] == "low"
    assert battery_gauge(36)["level"] == "good"


def test_battery_unknown_or_zero():
    gauge_en = battery_gauge(None)
    assert gauge_en["text"] == "n/a"
    assert gauge_en["percent"] == 0
    assert "level" not in gauge_en
    gauges_it = board_status.board_data({"brightness": 80, "battery": None}, "it")["gauges"]
    assert gauges_it[1]["text"] == "n.d."
    zero = battery_gauge(0)
    assert zero["text"] == "0%"
    assert zero["level"] == "critical"


def test_power_percent():
    assert board_status.board_data({"brightness": 10, "battery": 50}, "en")["gauges"][2]["percent"] == 49
    assert board_status.board_data({"brightness": 100, "battery": 50}, "en")["gauges"][2]["percent"] == 100


def test_sentence():
    assert board_status.sentence({"brightness": 80, "battery": 76}, "en") == (
        "Brightness 80 percent, battery 76 percent, about 0.6 watts."
    )


def test_sentence_italian_without_battery():
    assert board_status.sentence({"brightness": 80, "battery": None}, "it") == (
        "Luminosità 80 per cento, circa 0,6 watt."
    )


def test_sentence_unknown():
    assert board_status.sentence(None, "en") == "I can't read the board status right now."
