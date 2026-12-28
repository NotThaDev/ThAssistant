from app import board_status


def test_power_estimate():
    assert f"{board_status.power(10):.1f}" == "0.3"
    assert f"{board_status.power(50):.1f}" == "0.5"
    assert f"{board_status.power(100):.1f}" == "0.7"


def test_board_data():
    assert board_status.board_data({"brightness": 80, "battery": 76}, "en") == {
        "title": "Board status",
        "columns": [],
        "rows": [["Brightness", "80%"], ["Battery", "76%"], ["Power", "~0.6 W"]],
    }


def test_board_data_battery_unknown_or_zero():
    rows_en = board_status.board_data({"brightness": 80, "battery": None}, "en")["rows"]
    assert rows_en[1] == ["Battery", "n/a"]
    rows_it = board_status.board_data({"brightness": 80, "battery": None}, "it")["rows"]
    assert rows_it[1] == ["Batteria", "n.d."]
    rows_zero = board_status.board_data({"brightness": 80, "battery": 0}, "en")["rows"]
    assert rows_zero[1] == ["Battery", "0%"]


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
