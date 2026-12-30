import asyncio
import json
import logging
import math
import re
from collections.abc import AsyncIterable
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
import psycopg
from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field, StrictInt, field_validator, model_validator

from app import board_status, boards, computers, db, firmware, live, updates, weather
from app.auth import (
    COOKIE, TTL, ApiError, check_login, choose_password, new_cookie_value, require_session, secret_key_ok, setup_needed,
)
from app.config import LANGUAGES, get_language, get_llm_config, key_for
from app.providers import PRESETS, normalize_url, reports_daily_limit, summarize_usage
from app.usage import board_data as usage_board_data

log = logging.getLogger(__name__)

public = APIRouter(prefix="/api")  # login and the first-start setup only
router = APIRouter(prefix="/api", dependencies=[Depends(require_session)])

KEY_RE = re.compile(r"[\x21-\x7e]{1,500}")
STREAM_SECONDS = 1
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEMINI_HOST = "generativelanguage.googleapis.com"
ANTHROPIC_HOST = "api.anthropic.com"


class LoginIn(BaseModel):
    password: str


class SetupIn(BaseModel):
    password: str = Field(min_length=8, max_length=200)


class LLMIn(BaseModel):
    base_url: str
    model: str
    api_key: str | None = None


class WeatherIn(BaseModel):
    city: str
    lat: float
    lon: float


class SettingsIn(BaseModel):
    language: str | None = None
    llm: LLMIn | None = None
    weather: WeatherIn | None = None


class ModelsIn(BaseModel):
    base_url: str
    api_key: str | None = None


class ConnectionIn(BaseModel):
    base_url: str
    model: str
    api_key: str | None = None


class PairIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class CommandIn(BaseModel):
    model_config = {"extra": "forbid"}
    volume: StrictInt | None = Field(default=None, ge=0, le=100)
    brightness: StrictInt | None = Field(default=None, ge=10, le=100)  # never black
    wake: Literal[True] | None = None
    sleep: Literal[True] | None = None
    stop_ringing: Literal[True] | None = None
    dashboard: Literal["meteo", "orologio", "consumi", "stato", "none"] | None = None

    @model_validator(mode="after")
    def _one_key(self):
        if all(value is None for value in self.model_dump().values()):
            raise ValueError("no command")
        return self


class MessageIn(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def _length(cls, text: str) -> str:
        text = text.strip()
        if not 1 <= len(text) <= 500:
            raise ValueError("length")
        return text


class ComputerIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str | None = None
    is_default: Literal[True] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, name: str | None) -> str | None:
        if name is None:
            return None
        name = name.strip()
        if computers.clean_name(name) != name:  # empty, too long or with other characters
            raise ValueError("name")
        return name

    @model_validator(mode="after")
    def _one_field(self):
        if self.name is None and self.is_default is None:
            raise ValueError("no change")
        return self


def _invalid(fields: list[str]) -> ApiError:
    return ApiError(422, "invalid_input", fields=fields)


def _clean_url(url: str) -> str | None:
    url = normalize_url(url)
    if len(url) > 500 or "?" in url or "#" in url:
        return None
    try:
        parts = urlsplit(url)
        parts.port  # raises ValueError on a bad port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    return url


def _valid_model(model: str) -> bool:
    return 1 <= len(model.strip()) <= 200


def _valid_location(city: str, lat: float, lon: float) -> bool:
    return (1 <= len(city.strip()) <= 200 and math.isfinite(lat) and math.isfinite(lon)
            and -90 <= lat <= 90 and -180 <= lon <= 180)


def _last4(key: str | None) -> str | None:
    return key[-4:] if key and len(key) >= 12 else None


async def _settings_body() -> dict:
    config = await get_llm_config()
    city, lat, lon = await weather.location()
    return {
        "language": await get_language(),
        "llm": {
            "base_url": config.base_url,
            "model": config.model,
            "key": {"source": config.key_source, "last4": _last4(config.api_key)},
        },
        "weather": {"city": city, "lat": lat, "lon": lon},
        "presets": PRESETS,
    }


def _session() -> Response:
    response = Response(status_code=204)
    response.set_cookie(COOKIE, new_cookie_value(), max_age=TTL, httponly=True, samesite="strict", path="/")
    return response


@public.post("/login", status_code=204)
async def login(body: LoginIn) -> Response:
    await check_login(body.password)
    return _session()


@public.get("/setup")
async def setup_status() -> dict:
    return {"needed": setup_needed()}


@public.post("/setup", status_code=204)
async def setup(body: SetupIn, request: Request) -> Response:
    # When the page is open on the network, nobody else can choose the password first.
    if request.url.hostname not in ("localhost", "127.0.0.1"):
        raise ApiError(403, "local_only")
    await choose_password(body.password)
    return _session()


@router.post("/logout", status_code=204)
async def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", path="/")
    return response


@router.get("/status")
async def status() -> dict:
    db_ok = await db.ping()
    if not db_ok:
        return {"db": "error", "key_source": None, "last_answer_at": None}
    config = await get_llm_config()
    last = await db.get_last_answer_at()
    return {"db": "ok", "key_source": config.key_source, "last_answer_at": last.isoformat() if last else None}


def _with_power(report: dict) -> dict:
    return {**report, "power": round(board_status.power(report["brightness"]), 1),
            "power_max": round(board_status.MAX_WATTS, 1)}


def _board_live(device_id: str) -> dict | None:
    snapshot = live.snapshot(device_id)
    return None if snapshot is None else _with_power(snapshot)


def _board_last(device_id: str) -> dict | None:
    last = live.last(device_id)
    return None if last is None else _with_power(last)


def _db_down() -> dict:
    return {"status": {"db": "error", "key_source": None, "last_answer_at": None}, "boards": None}


async def _live_state() -> dict:
    # Once the stream has answered, no exception handler can act: the error becomes the answer.
    try:
        state = await status()
        if state["db"] == "error":
            return _db_down()
        rows = await db.list_boards()
        for board in rows:
            await boards.restore(board["id"])
    except psycopg.Error:
        return _db_down()
    return {"status": state, "boards": [
        {**board, "live": _board_live(board["id"]), "last": _board_last(board["id"]),
         "samples": live.samples(board["id"])} for board in rows
    ]}


@router.get("/status/stream", response_class=EventSourceResponse)
async def status_stream(request: Request) -> AsyncIterable[dict]:
    with live.watch():
        while not live.closing:
            try:
                require_session(request)  # it can expire while the page stays open
            except ApiError:
                return
            yield await _live_state()
            await asyncio.sleep(STREAM_SECONDS)


@router.get("/settings")
async def get_settings_route() -> dict:
    return await _settings_body()


@router.put("/settings")
async def put_settings(body: SettingsIn) -> dict:
    fields = body.model_fields_set
    invalid: list[str] = []
    if "language" in fields and body.language not in LANGUAGES:
        invalid.append("language")
    if "llm" in fields:
        if body.llm is None:
            invalid.append("llm")
        else:
            if _clean_url(body.llm.base_url) is None:
                invalid.append("llm.base_url")
            if not _valid_model(body.llm.model):
                invalid.append("llm.model")
            if body.llm.api_key is not None and not KEY_RE.fullmatch(body.llm.api_key):
                invalid.append("llm.api_key")
    if "weather" in fields and body.weather is not None:
        if not _valid_location(body.weather.city, body.weather.lat, body.weather.lon):
            invalid.append("weather")
    if invalid:
        raise _invalid(invalid)

    values: dict[str, str | None] = {}
    if "language" in fields:
        values["language"] = body.language
    if "llm" in fields:
        llm = body.llm
        effective = await get_llm_config()  # the URL the stored key belongs to
        url = _clean_url(llm.base_url)
        values["llm_base_url"] = url
        values["llm_model"] = llm.model.strip()
        if "api_key" in llm.model_fields_set:
            values["llm_api_key"] = llm.api_key  # None removes it
        elif url != effective.base_url:
            values["llm_api_key"] = None  # a key must never reach a different provider
        if values.get("llm_api_key") and not secret_key_ok():
            raise ApiError(503, "bad_secret_key")
    if "weather" in fields:
        w = body.weather
        if w is None:
            values.update(weather_city=None, weather_lat=None, weather_lon=None)
        else:
            values.update(weather_city=w.city.strip(), weather_lat=str(w.lat), weather_lon=str(w.lon))
    if values:
        await db.save_settings(values)
    return await _settings_body()


async def _fetch_models(url: str, key: str | None) -> tuple[str, list[str]]:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    params = None
    host = urlsplit(url).hostname
    if host == ANTHROPIC_HOST:
        headers["anthropic-version"] = "2023-06-01"
        params = {"limit": "1000"}
    try:
        # No redirects: the key must not follow the request to another host.
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            resp = await client.get(f"{url}/models", headers=headers, params=params)
        if resp.status_code in (401, 403) or (resp.status_code == 400 and host == GEMINI_HOST):
            return "key_rejected", []
        if resp.status_code != 200:
            return "unreachable", []
        entries = list(resp.json()["data"] or [])
    except Exception as e:  # never log the URL or headers: only the exception type
        log.warning("model list failed: %s", type(e).__name__)
        return "unreachable", []
    ids = [m.get("id") for m in entries if isinstance(m, dict)]
    return "ok", [i for i in ids if isinstance(i, str) and _valid_model(i)]


async def _check_models(url: str, model: str, key: str | None) -> str:
    result, ids = await _fetch_models(url, key)
    if result != "ok":
        return result

    def name(model_id: str) -> str:
        return model_id.removeprefix("models/").removesuffix(":latest")

    return "ok" if any(name(i) == name(model) for i in ids) else "model_not_found"


@router.post("/settings/test")
async def test_connection(body: ConnectionIn) -> dict:
    url = _clean_url(body.base_url)
    if url is None:
        raise _invalid(["base_url"])
    if not _valid_model(body.model):
        raise _invalid(["model"])
    if body.api_key and not KEY_RE.fullmatch(body.api_key):
        raise _invalid(["api_key"])
    key = body.api_key or await key_for(url)  # a typed key is sent only to the URL it was typed for
    return {"result": await _check_models(url, body.model.strip(), key), "key_sent": bool(key)}


@router.post("/models")  # POST: a typed key must not end up in a URL
async def list_models(body: ModelsIn) -> dict:
    url = _clean_url(body.base_url)
    if url is None:
        raise _invalid(["base_url"])
    if body.api_key and not KEY_RE.fullmatch(body.api_key):
        raise _invalid(["api_key"])
    key = body.api_key or await key_for(url)
    result, ids = await _fetch_models(url, key)
    if urlsplit(url).hostname == GEMINI_HOST:
        ids = [i.removeprefix("models/") for i in ids]
    return {"result": result, "models": sorted(set(ids))[:500], "key_sent": bool(key)}


@router.get("/cities")
async def cities(q: str = Query(min_length=2, max_length=100)) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            # "it" matches Italian and English names; "en" does not find Milano or Roma in Italy.
            resp = await client.get(GEOCODING_URL, params={"name": q, "count": 8, "language": "it"})
            resp.raise_for_status()
            results = resp.json().get("results", [])
    except Exception as e:
        log.warning("city search failed: %s", type(e).__name__)
        raise ApiError(503, "city_search_unavailable")
    return [
        {"name": r["name"], "region": r.get("admin1"), "country": r.get("country"),
         "lat": r["latitude"], "lon": r["longitude"]}
        for r in results
    ]


@router.get("/devices")
async def devices() -> list[dict]:
    return await db.get_devices()


@router.get("/boards")
async def list_boards() -> list[dict]:
    rows = await db.list_boards()
    for board in rows:
        await boards.restore(board["id"])
    return [{**board, "live": live.snapshot(board["id"]),
             "update": await updates.view(board["id"], live.report_of(board["id"]))} for board in rows]


async def _reachable(device_id: str) -> None:
    board = await db.get_board(device_id)
    if board is None:
        raise ApiError(404, "not_found")
    if board["token_hash"] is None or not live.online(device_id):
        raise ApiError(409, "board_offline")


@router.get("/computers")
async def list_computers() -> dict:
    return {
        "available": bool(computers.certificate),  # False: SECRET_KEY is not set, nobody can pair
        "computers": [
            {
                "id": c["id"],
                "name": c["name"],
                "is_default": c["is_default"],
                "online": computers.online(c["id"]),
                "last_seen": c["last_seen"],
            }
            for c in await db.list_computers()
        ],
    }


@router.patch("/computers/{computer_id}", status_code=204)
async def update_computer(computer_id: str, body: ComputerIn) -> Response:
    if body.name is not None:
        result = await db.rename_computer(computer_id, body.name)
        if result == "missing":
            raise ApiError(404, "not_found")
        if result == "taken":
            raise ApiError(409, "name_taken")
    if body.is_default and not await db.set_default_computer(computer_id):
        raise ApiError(404, "not_found")
    return Response(status_code=204)


@router.delete("/computers/{computer_id}", status_code=204)
async def remove_computer(computer_id: str) -> Response:
    if not await computers.remove(computer_id):
        raise ApiError(404, "not_found")
    return Response(status_code=204)


@router.post("/boards/{device_id}/command", status_code=204)
async def board_command(device_id: str, body: CommandIn) -> Response:
    await _reachable(device_id)
    commands = body.model_dump(exclude_none=True)
    if body.dashboard:
        commands["dashboard"] = {"name": body.dashboard}
    data = None
    if body.dashboard == "meteo":
        try:
            data = weather.board_data(await weather.saved_forecast(), await get_language())
        except weather.WeatherUnavailable:
            raise ApiError(503, "weather_unavailable")
    elif body.dashboard == "consumi":
        data = usage_board_data(await usage(), await get_language())
    elif body.dashboard == "stato":
        language = await get_language()
        report = live.snapshot(device_id)
        if report is None:  # the board went away after _reachable()
            raise ApiError(409, "board_offline")
        data = board_status.board_data(report, language)
    if data is not None:
        commands["dashboard"]["data"] = json.dumps(data, ensure_ascii=False)  # as in the board's show_dashboard tool
    live.queue(device_id, commands)
    return Response(status_code=204)


async def _bundle(source: str, version: str) -> firmware.Bundle:
    if source == "github":  # a download can take a minute: the caller checks the board after it
        bundle = await firmware.download(version, updates.in_use_versions())
        if bundle is None:
            raise ApiError(503, "github_unavailable")
        return bundle
    bundle = firmware.find("local", version)
    if bundle is None:
        raise ApiError(404, "not_found")
    return bundle


class UpdateIn(BaseModel):
    source: Literal["github", "local"]
    version: str | None = Field(default=None, pattern=f"^{firmware.VERSION_PATTERN}$")

    @model_validator(mode="after")
    def version_for_github_only(self):  # a local update builds its own version
        if (self.source == "github") != (self.version is not None):
            raise ValueError("version is required for github and refused for local")
        return self


FirmwareVersion = Path(pattern=f"^{firmware.VERSION_PATTERN}$")


@router.post("/boards/{device_id}/update", status_code=204)
async def board_update(device_id: str, body: UpdateIn) -> Response:
    # "Update" and "Reinstall" are the same: the app and the assets are sent again either way.
    await _reachable(device_id)
    if updates.in_progress(device_id):
        raise ApiError(409, "already_updating")
    if (code := updates.blocked(device_id)) is not None:
        raise ApiError(409, code)
    updates.begin(device_id, body.source, body.version)  # the build or the download, and the send, follow in the background
    return Response(status_code=204)


@router.get("/firmware")
async def firmware_state() -> dict:
    github, builder = await asyncio.gather(firmware.github_latest(), firmware.builder_state())
    return {"github": {"state": github[0], "version": github[1]},
            "local": {**builder, "version": firmware.local_version()}}


@router.post("/firmware/build", status_code=202)
async def firmware_build() -> JSONResponse:
    state = await firmware.start_build()
    if state is None:
        raise ApiError(503, "builder_off")
    return JSONResponse(state, status_code=202)


@router.get("/firmware/{source}/{version}")
async def firmware_parts(source: Literal["github", "local"], version: Annotated[str, FirmwareVersion]) -> dict:
    bundle = await _bundle(source, version)
    parts = sorted(bundle.parts.items(), key=lambda item: item[1].address)
    return {"version": bundle.version,
            "parts": [{"name": name, "address": part.address, "size": part.size} for name, part in parts]}


@router.get("/firmware/{source}/{version}/{name}")  # a name is only looked up in the bundle, never used as a path
async def firmware_part(source: Literal["github", "local"], version: Annotated[str, FirmwareVersion], name: str) -> FileResponse:
    bundle = firmware.find(source, version)  # never downloads
    part = bundle.parts.get(name) if bundle else None
    if part is None:
        raise ApiError(404, "not_found")
    return FileResponse(part.path, media_type="application/octet-stream")


@router.post("/boards/{device_id}/message", status_code=204)
async def board_message(device_id: str, body: MessageIn) -> Response:
    await _reachable(device_id)
    session = live.session_of(device_id)
    if session is not None:
        await session.ask(body.text)
    else:  # the board is asleep: it takes the text on its next `listen start`
        live.put_text(device_id, body.text)
        live.queue(device_id, {"wake": True})
    return Response(status_code=204)


@router.post("/boards")
async def pair_board(body: PairIn) -> dict:
    device_id = await boards.approve(body.code)
    if device_id is None:
        raise ApiError(404, "unknown_code")
    return {"id": device_id}


@router.delete("/boards/{device_id}", status_code=204)
async def remove_board(device_id: str) -> Response:
    if not await boards.remove(device_id):
        raise ApiError(404, "not_found")
    return Response(status_code=204)


@router.get("/history")
async def history(
    device: str = Query(min_length=1, max_length=200),
    before: int | None = None,
    limit: int = 50,
) -> dict:
    limit = max(1, min(limit, 100))
    turns = await db.get_turns(device, before, limit)
    return {"turns": turns, "next_before": turns[-1]["id"] if len(turns) == limit else None}


@router.get("/usage")
async def usage() -> dict:
    config = await get_llm_config()
    data = await db.get_usage(config.model, config.base_url)
    summary = summarize_usage(data["rows"], data["today"])
    daily = reports_daily_limit(config.base_url) and None not in (data["remaining_requests"], data["limit_requests"])
    for key in ("remaining_requests", "limit_requests", "limits_at"):
        summary[key] = data[key] if daily else None
    return summary
