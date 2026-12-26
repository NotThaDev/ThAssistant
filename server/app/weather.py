import json
import logging

import httpx

from app import db
from app.config import settings

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"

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


async def get_weather() -> str:
    city, lat, lon = await location()
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(URL, params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "forecast_days": 1,
                "timezone": "auto",
            })
            resp.raise_for_status()
            data = resp.json()

        current = data["current"]
        daily = data["daily"]
        return json.dumps({
            "citta": city,
            "temperatura": current["temperature_2m"],
            "condizione": _CONDITIONS.get(int(current["weather_code"]), "sconosciuta"),
            "massima": daily["temperature_2m_max"][0],
            "minima": daily["temperature_2m_min"][0],
            "probabilita_pioggia": daily["precipitation_probability_max"][0],
        }, ensure_ascii=False)
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return "Errore: meteo non disponibile"
