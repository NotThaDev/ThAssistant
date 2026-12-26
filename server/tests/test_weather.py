import json

import httpx
import pytest

from app import weather
from app.config import settings


def patch_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        weather.httpx, "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def forecast(code=3):
    return {
        "current": {"temperature_2m": 12.4, "weather_code": code},
        "daily": {
            "temperature_2m_max": [15.0],
            "temperature_2m_min": [7.5],
            "precipitation_probability_max": [40],
            "weather_code": [code],
        },
    }


async def test_ok_response_is_compact_json(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=forecast(code=3))

    patch_transport(monkeypatch, handler)
    result = json.loads(await weather.get_weather())

    assert result == {
        "citta": settings.weather_city,
        "temperatura": 12.4,
        "condizione": "Coperto",
        "condizione_en": "Overcast",
        "massima": 15.0,
        "minima": 7.5,
        "probabilita_pioggia": 40,
    }
    assert seen["url"].startswith("https://api.open-meteo.com/v1/forecast?")
    assert "forecast_days=2" in seen["url"]
    assert "timezone=auto" in seen["url"]


async def test_unknown_weather_code_is_sconosciuta(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=forecast(code=12345)))
    assert json.loads(await weather.get_weather())["condizione"] == "sconosciuta"


async def test_http_error_returns_error_string(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(500))
    assert await weather.get_weather() == "Errore: meteo non disponibile"


async def test_connection_error_returns_error_string(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    patch_transport(monkeypatch, handler)
    assert await weather.get_weather() == "Errore: meteo non disponibile"


async def test_malformed_body_returns_error_string(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json={"current": {}}))
    assert await weather.get_weather() == "Errore: meteo non disponibile"


async def test_non_json_body_returns_error_string(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, text="<html>"))
    assert await weather.get_weather() == "Errore: meteo non disponibile"


def test_tool_definition_has_no_parameters():
    assert weather.TOOL["type"] == "function"
    assert weather.TOOL["function"]["name"] == "get_weather"
    assert weather.TOOL["function"]["parameters"]["properties"] == {}


async def test_real_open_meteo_call():
    # Needs network access; hits the real API once.
    result = await weather.get_weather()
    assert not result.startswith("Errore"), result
    data = json.loads(result)
    assert set(data) == {"citta", "temperatura", "condizione", "condizione_en", "massima", "minima", "probabilita_pioggia"}


def two_day_forecast():
    return {
        "current": {"temperature_2m": 12.4, "weather_code": 0},
        "daily": {
            "temperature_2m_max": [15.0, 22.5],
            "temperature_2m_min": [7.5, 9.0],
            "precipitation_probability_max": [40, 80],
            "weather_code": [0, 63],
        },
    }


async def test_tomorrow_uses_the_second_day(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=two_day_forecast()))
    data = await weather.forecast("Napoli", 40.8, 14.2, tomorrow=True)
    assert data == {
        "citta": "Napoli", "temperatura": None, "condizione": "Pioggia", "condizione_en": "Rain",
        "massima": 22.5, "minima": 9.0, "probabilita_pioggia": 80,
    }


async def test_forecast_error_raises_weather_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("down")

    patch_transport(monkeypatch, handler)
    with pytest.raises(weather.WeatherUnavailable):
        await weather.forecast("Roma", 41.9, 12.5)


async def test_geocode_returns_the_first_match(monkeypatch):
    body = {"results": [{"name": "Milano", "latitude": 45.46, "longitude": 9.19}, {"name": "x"}]}
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=body))
    assert await weather.geocode("milan") == ("Milano", 45.46, 9.19)


async def test_geocode_without_results_is_none(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json={}))
    assert await weather.geocode("Marte") is None


async def test_geocode_network_error_raises(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("down")

    patch_transport(monkeypatch, handler)
    with pytest.raises(httpx.HTTPError):
        await weather.geocode("Roma")
