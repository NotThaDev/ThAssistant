"""The board status view: the estimated power, the gauges for the board and the spoken answer."""
from app.texts import TEXTS


def power(brightness: int) -> float:
    """Watts, from Freenove's typical currents at 5 V: the board has no current sensor."""
    return 5 * (0.061 + 0.079 * brightness / 100)


MAX_WATTS = power(100)


def _gauge(label: str, text: str, percent: int, level: str | None = None) -> dict:
    return {"label": label, "text": text, "percent": percent, **({"level": level} if level else {})}


def board_data(report: dict, language: str) -> dict:
    """The three gauges for the board, from its last report. `percent` fills the arc, `level` colours the battery."""
    texts = TEXTS[language]
    brightness, battery = report["brightness"], report.get("battery")
    if battery is None:
        level = None
    else:
        level = "critical" if battery <= 15 else "low" if battery <= 35 else "good"
    return {
        "title": texts["status_title"],
        "gauges": [
            _gauge(texts["status_brightness"], f"{brightness}%", brightness),
            _gauge(texts["status_battery"], texts["status_na"] if battery is None else f"{battery}%", battery or 0, level),
            _gauge(texts["status_power"], f"~{power(brightness):.1f} W", round(100 * power(brightness) / MAX_WATTS)),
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
