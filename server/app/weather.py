import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app import db
from app.config import settings
from app.texts import TEXTS

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get current weather conditions and today's forecast (max/min temperature, chance of rain) for the user's city.",
        "parameters": {"type": "object", "properties": {}},
    },
}

# WMO weather interpretation codes, Italian labels
_CONDITIONS = {
    0: "Sereno",
    1: "Prevalentemente sereno",
    2: "Parzialmente nuvoloso",
    3: "Coperto",
    45: "Nebbia",
    48: "Nebbia con brina",
    51: "Pioggerella leggera",
    53: "Pioggerella",
    55: "Pioggerella intensa",
    56: "Pioggerella gelata leggera",
    57: "Pioggerella gelata",
    61: "Pioggia leggera",
    63: "Pioggia",
    65: "Pioggia intensa",
    66: "Pioggia gelata leggera",
    67: "Pioggia gelata",
    71: "Neve leggera",
    73: "Neve",
    75: "Neve intensa",
    77: "Nevischio",
    80: "Rovesci leggeri",
    81: "Rovesci",
    82: "Rovesci violenti",
    85: "Rovesci di neve leggeri",
    86: "Rovesci di neve",
    95: "Temporale",
    96: "Temporale con grandine",
    99: "Temporale con grandine forte",
}
_CONDITIONS_EN = {
    0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog with rime",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Light freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Light freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers", 81: "Showers",
    82: "Violent showers", 85: "Light snow showers", 86: "Snow showers", 95: "Thunderstorm",
    96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}
# Drawing for each code on the board: the names are the ones its dashboard knows.
_ICONS = {
    0: "sun", 1: "sun", 2: "partly", 3: "cloud", 45: "fog", 48: "fog",
    71: "snow", 73: "snow", 75: "snow", 77: "snow", 85: "snow", 86: "snow", 95: "storm", 96: "storm", 99: "storm",
}


def _icon(code: int, night: bool) -> str:
    if code not in _CONDITIONS:
        return ""
    icon = _ICONS.get(code, "rain")
    return "moon" if night and icon == "sun" else icon


class WeatherUnavailable(Exception):
    pass


def _valid(city, lat, lon) -> tuple[str, float, float] | None:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (city and len(city) <= 200 and -90 <= lat <= 90 and -180 <= lon <= 180):  # NaN fails both
        return None
    return city, lat, lon


async def location() -> tuple[str, float, float]:
    try:
        values = await db.get_settings(["weather_city", "weather_lat", "weather_lon"])
    except Exception:
        log.warning("cannot read the weather settings, using .env")
        values = {}
    saved = _valid(values.get("weather_city"), values.get("weather_lat"), values.get("weather_lon"))
    return saved or (settings.weather_city, settings.weather_lat, settings.weather_lon)


async def geocode(name: str) -> tuple[str, float, float] | None:
    """Best match for a city name, None if there is none. Raises httpx.HTTPError on network errors."""
    async with httpx.AsyncClient(timeout=5) as client:
        resp = await client.get(GEOCODING_URL, params={"name": name, "count": 1, "language": "it"})
        resp.raise_for_status()
    results = resp.json().get("results")
    if not results:
        return None
    r = results[0]
    return r["name"], r["latitude"], r["longitude"]


async def forecast(city: str, lat: float, lon: float, day: int = 0) -> dict:
    """Today's conditions, or the forecast for `day` days from now (no current temperature there).
    Whole degrees here, so the model, the local answers and the board all give the same numbers."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(URL, params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,weather_code,is_day",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "forecast_days": day + 1,
                "timezone": "auto",
            })
            resp.raise_for_status()
            data = resp.json()

        current, daily = data["current"], data["daily"]
        code = int(daily["weather_code"][day] if day else current["weather_code"])
        return {
            "citta": city,
            "temperatura": None if day else round(current["temperature_2m"]),
            "condizione": _CONDITIONS.get(code, "sconosciuta"),
            "condizione_en": _CONDITIONS_EN.get(code, "unknown"),
            "icona": _icon(code, night=not day and current.get("is_day") == 0),
            "massima": round(daily["temperature_2m_max"][day]),
            "minima": round(daily["temperature_2m_min"][day]),
            "probabilita_pioggia": daily["precipitation_probability_max"][day],
        }
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as e:
        raise WeatherUnavailable from e


async def saved_forecast() -> dict:
    """Today in the saved city: what the get_weather tool returns. Raises WeatherUnavailable."""
    return await forecast(*await location())


def day_name(day: int, language: str) -> str:
    """"Today 28/12", "Wednesday 30/12"."""
    when = datetime.now(ZoneInfo("Europe/Rome")) + timedelta(days=day)
    texts = TEXTS[language]
    name = (texts["day_today"], texts["day_tomorrow"])[day] if day < 2 else texts["weekdays"][when.weekday()]
    return f"{name} {when:%d/%m}"


def board_data(data: dict, language: str, day: int = 0) -> dict:
    """A forecast as the board's weather dashboard wants it: words in Tha's language."""
    return {
        "city": data["citta"],
        "day": day_name(day, language),
        "text": data["condizione_en" if language == "en" else "condizione"],
        "icon": data["icona"],
        "temp": data["temperatura"],
        "max": data["massima"], "min": data["minima"], "rain": data["probabilita_pioggia"],
    }
