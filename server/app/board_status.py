"""The board status view: the estimated power, the table for the board and the spoken answer."""
from app.texts import TEXTS


def power(brightness: int) -> float:
    """Watts, from Freenove's typical currents at 5 V: the board has no current sensor."""
    return 5 * (0.061 + 0.079 * brightness / 100)


def board_data(report: dict, language: str) -> dict:
    """The table for the board, from its last report."""
    texts = TEXTS[language]
    battery = report.get("battery")
    return {
        "title": texts["status_title"],
        "columns": [],
        "rows": [
            [texts["status_brightness"], f"{report['brightness']}%"],
            [texts["status_battery"], texts["status_na"] if battery is None else f"{battery}%"],
            [texts["status_power"], f"~{power(report['brightness']):.1f} W"],
        ],
    }


def sentence(report: dict | None, language: str) -> str:
    texts = TEXTS[language]
    if report is None:
        return texts["status_unknown"]
    watts = f"{power(report['brightness']):.1f}"
    if language == "it":
        watts = watts.replace(".", ",")
    battery = report.get("battery")
    key = "status_no_battery" if battery is None else "status"
    return texts[key].format(brightness=report["brightness"], battery=battery, power=watts)
