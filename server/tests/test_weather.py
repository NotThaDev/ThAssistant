from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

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


async def test_ok_response_is_a_dict(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=forecast(code=3))

    patch_transport(monkeypatch, handler)
    result = await weather.saved_forecast()

    assert result == {
        "citta": settings.weather_city,
        "temperatura": 12,
        "condizione": "Coperto",
        "condizione_en": "Overcast",
        "icona": "cloud",
        "massima": 15,
        "minima": 8,
        "probabilita_pioggia": 40,
    }
    assert seen["url"].startswith("https://api.open-meteo.com/v1/forecast?")
    assert "forecast_days=1" in seen["url"]
    assert "timezone=auto" in seen["url"]
    assert "is_day" in seen["url"]


async def test_unknown_weather_code_is_sconosciuta(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=forecast(code=12345)))
    result = await weather.saved_forecast()
    assert result["condizione"] == "sconosciuta"
    assert result["icona"] == ""


async def test_http_error_raises_weather_unavailable(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(500))
    with pytest.raises(weather.WeatherUnavailable):
        await weather.saved_forecast()


async def test_connection_error_raises_weather_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    patch_transport(monkeypatch, handler)
    with pytest.raises(weather.WeatherUnavailable):
        await weather.saved_forecast()


async def test_malformed_body_raises_weather_unavailable(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json={"current": {}}))
    with pytest.raises(weather.WeatherUnavailable):
        await weather.saved_forecast()


async def test_non_json_body_raises_weather_unavailable(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, text="<html>"))
    with pytest.raises(weather.WeatherUnavailable):
        await weather.saved_forecast()


def test_tool_definition_has_no_parameters():
    assert weather.TOOL["type"] == "function"
    assert weather.TOOL["function"]["name"] == "get_weather"
    assert weather.TOOL["function"]["parameters"]["properties"] == {}


async def test_real_open_meteo_call():
    # Needs network access; hits the real API once.
    data = await weather.saved_forecast()
    assert set(data) == {
        "citta", "temperatura", "condizione", "condizione_en", "icona", "massima", "minima", "probabilita_pioggia",
    }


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
    data = await weather.forecast("Napoli", 40.8, 14.2, 1)
    assert data == {
        "citta": "Napoli", "temperatura": None, "condizione": "Pioggia", "condizione_en": "Rain",
        "icona": "rain", "massima": 22, "minima": 9, "probabilita_pioggia": 80,
    }


async def test_code_63_is_rain(monkeypatch):
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=forecast(code=63)))
    assert (await weather.saved_forecast())["icona"] == "rain"


async def test_is_day_zero_gives_moon_for_clear_sky(monkeypatch):
    body = forecast(code=0)
    body["current"]["is_day"] = 0
    patch_transport(monkeypatch, lambda request: httpx.Response(200, json=body))
    assert (await weather.saved_forecast())["icona"] == "moon"


async def test_forecast_error_raises_weather_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("down")

    patch_transport(monkeypatch, handler)
    with pytest.raises(weather.WeatherUnavailable):
        await weather.forecast("Roma", 41.9, 12.5)


def test_icon_sun_by_day_and_moon_by_night():
    assert weather._icon(0, night=False) == "sun"
    assert weather._icon(0, night=True) == "moon"
    assert weather._icon(3, night=True) == "cloud"


def test_icon_unknown_code_is_empty():
    assert weather._icon(12345, night=False) == ""


def test_every_known_code_has_a_board_icon():
    names = {"sun", "partly", "cloud", "fog", "rain", "snow", "storm"}
    for code in weather._CONDITIONS:
        assert weather._icon(code, night=False) in names, code


def test_board_data_english_today():
    data = {
        "citta": "Milano", "temperatura": 12, "condizione": "Coperto", "condizione_en": "Overcast",
        "icona": "cloud", "massima": 16, "minima": 7, "probabilita_pioggia": 40,
    }
    result = weather.board_data(data, "en")
    now = datetime.now(ZoneInfo("Europe/Rome"))
    assert result == {
        "city": "Milano", "day": f"Today {now:%d/%m}", "text": "Overcast", "icon": "cloud",
        "temp": 12, "max": 16, "min": 7, "rain": 40,
    }


def test_board_data_italian_tomorrow_keeps_missing_values():
    data = {
        "citta": "Roma", "temperatura": None, "condizione": "Pioggia", "condizione_en": "Rain",
        "icona": "rain", "massima": 23, "minima": 9, "probabilita_pioggia": None,
    }
    result = weather.board_data(data, "it", 1)
    tomorrow = datetime.now(ZoneInfo("Europe/Rome")) + timedelta(days=1)
    assert result == {
        "city": "Roma", "day": f"Domani {tomorrow:%d/%m}", "text": "Pioggia", "icon": "rain",
        "temp": None, "max": 23, "min": 9, "rain": None,
    }


def test_day_name():
    when = datetime.now(ZoneInfo("Europe/Rome")) + timedelta(days=3)
    assert weather.day_name(3, "en") == f"{when:%A %d/%m}"
    assert weather.day_name(0, "it").startswith("Oggi ") and weather.day_name(1, "it").startswith("Domani ")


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
