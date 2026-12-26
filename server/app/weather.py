import json

import httpx

from app.config import settings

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


async def get_weather() -> str:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(URL, params={
                "latitude": settings.weather_lat,
                "longitude": settings.weather_lon,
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
            "citta": settings.weather_city,
            "temperatura": current["temperature_2m"],
            "condizione": _CONDITIONS.get(int(current["weather_code"]), "sconosciuta"),
            "massima": daily["temperature_2m_max"][0],
            "minima": daily["temperature_2m_min"][0],
            "probabilita_pioggia": daily["precipitation_probability_max"][0],
        }, ensure_ascii=False)
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return "Errore: meteo non disponibile"
