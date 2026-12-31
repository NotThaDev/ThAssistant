"""Firmware updates over Wi-Fi: the board fetches the app and the assets with a one-use ticket, then reports what it runs."""
import asyncio
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import AsyncIterator

import anyio

from app import db, firmware, live
from app.firmware import Bundle, Part

log = logging.getLogger(__name__)

CHUNK = 64 * 1024
TICKET_TTL = 600  # seconds
COMMAND_WAIT = 30  # seconds a queued command may take to reach the board
NO_ANSWER = 900  # seconds without a report during an update
ATTEMPTS = 3  # tries to send the assets
POLL = 1  # seconds between two looks at the builder or at the board
BUILD_WAIT = 3600  # seconds a build may take
BUILDER_MISSES = 10  # answers 'off' in a row before the build is lost: a busy builder can miss a 2 s timeout
BUSY_WAIT = 60  # seconds a board may stay busy before the update gives up
PREPARING = ("build", "fetch")  # before anything is sent: nothing is stored, no report matters


@dataclass(eq=False)
class Update:
    stage: str  # "build", "fetch", "app" or "assets"
    source: str  # "local" or "github"
    bundle: Bundle | None = None  # what this update sends, once it is built or downloaded
    ticket: str | None = None  # the last ticket issued for this stage
    size: int = 0
    sent: int = 0
    started: bool = False  # the board used the ticket
    at: float = field(default_factory=time.monotonic)  # when the current command was queued
    finished_at: float | None = None  # when the last byte of the app was served
    active_at: float = field(default_factory=time.monotonic)
    attempts: int = 0
    restored: bool = False  # found in the database after a restart
    error: str | None = None
    done: bool = False
    percent: int = 0  # of the build
    log: str | None = None  # the output of a failed build
    task: asyncio.Task | None = None  # prepares the update, then sends it


_updates: dict[str, Update] = {}
_tickets: dict[str, tuple[str, Update, Part, float]] = {}  # ticket -> (device_id, update, part, expires)


def _rebooted(report: dict, since: float) -> bool:
    uptime = report.get("uptime")
    return uptime is None or uptime < time.monotonic() - since


def in_progress(device_id: str) -> bool:
    update = _updates.get(device_id)
    return update is not None and not (update.error or update.done)


def in_use_versions() -> set[str]:
    return {update.bundle.version for device_id, update in _updates.items()
            if in_progress(device_id) and update.bundle is not None and update.bundle.source == "github"}


def blocked(device_id: str) -> str | None:
    """Why the board cannot take an update now, or None."""
    report = live.report_of(device_id)
    if report is None:
        return "board_offline"
    if report["assets"] is None:
        return "needs_cable"
    if live.session_of(device_id) is not None or report["timer"] is not None or report["ringing"]:
        return "board_busy"
    battery = report.get("battery")
    if battery is not None and battery < 30 and not (report.get("charging") or report.get("usb")):
        return "battery_low"
    return None


def begin(device_id: str, source: str, version: str | None) -> None:
    # No await before the Update exists: the caller's in-progress check and this line cannot interleave.
    update = _updates[device_id] = Update(stage="build" if source == "local" else "fetch", source=source)
    update.task = asyncio.create_task(_prepare(device_id, update, version))


async def _prepare(device_id: str, update: Update, version: str | None) -> None:
    try:
        if update.source == "local":
            if not await _build(device_id, update):
                return
        else:
            update.bundle = await firmware.download(version, in_use_versions())
            if update.bundle is None:
                await fail(device_id, update, "github_unavailable")
                return
        if not await _wait_for_board(device_id, update):
            return
        await _send(device_id, update)
    except asyncio.CancelledError:  # the board was removed or the server stops
        raise
    except Exception:
        log.exception("firmware update of %s stopped", device_id)
        await fail(device_id, update, "interrupted")


async def _build(device_id: str, update: Update) -> bool:
    if await firmware.start_build() is None:
        await fail(device_id, update, "builder_off")
        return False
    misses = 0
    deadline = time.monotonic() + BUILD_WAIT
    while True:
        state = await firmware.builder_state()
        if _updates.get(device_id) is not update:  # the board was removed meanwhile
            return False
        if state["state"] == "done":
            update.bundle = firmware.find("local", state["version"] or "")
            if update.bundle is None:
                update.log = "the build left no firmware"
                await fail(device_id, update, "build_failed")
            return update.bundle is not None
        if state["state"] == "building":
            misses = 0
            update.percent = state["percent"]
        elif state["state"] == "failed":
            update.log = state["error"]
            await fail(device_id, update, "build_failed")
            return False
        elif state["state"] == "off":
            misses += 1
            if misses >= BUILDER_MISSES:
                await fail(device_id, update, "builder_lost")
                return False
        else:  # "idle": the builder restarted and forgot the build
            await fail(device_id, update, "builder_lost")
            return False
        if time.monotonic() > deadline:
            await fail(device_id, update, "builder_lost")
            return False
        await asyncio.sleep(POLL)


async def _wait_for_board(device_id: str, update: Update) -> bool:
    deadline = time.monotonic() + BUSY_WAIT
    code = blocked(device_id)
    while code in ("board_busy", "board_offline") and time.monotonic() < deadline:
        await asyncio.sleep(POLL)
        code = blocked(device_id)
    if code is not None:
        await fail(device_id, update, code)
        return False
    return True


async def _send(device_id: str, update: Update) -> None:
    bundle = update.bundle
    update.stage, update.at = "app", time.monotonic()
    update.active_at = update.at
    await db.set_updating(device_id, f"{bundle.source} {bundle.version}")
    if _updates.get(device_id) is not update:  # the board was removed while the target was stored
        if device_id not in _updates:
            await db.set_updating(device_id, None)
        return
    _command(device_id, update, "app", bundle.app, {"version": bundle.version})


async def stop() -> None:
    """Cancels the updates still being prepared when the server stops."""
    tasks = [update.task for update in _updates.values() if update.task is not None and not update.task.done()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def _issue(device_id: str, update: Update, part: Part) -> None:
    now = time.monotonic()
    for ticket in [t for t, (d, _, _, expires) in _tickets.items() if d == device_id or expires <= now]:
        del _tickets[ticket]
    update.ticket = secrets.token_urlsafe(32)
    _tickets[update.ticket] = (device_id, update, part, now + TICKET_TTL)


def _command(device_id: str, update: Update, stage: str, part: Part, extra: dict) -> None:
    _issue(device_id, update, part)
    update.size, update.sent, update.started, update.at = part.size, 0, False, time.monotonic()
    live.queue(device_id, {"update": {stage: f"/xiaozhi/firmware/{update.ticket}", **extra}})


async def restore(pairs: list[tuple[str, str]]) -> None:
    for device_id, target in pairs:
        source, _, version = target.partition(" ")
        bundle = firmware.find(source, version)
        if bundle is None:  # nothing to send: the board keeps what it has
            await db.set_updating(device_id, None)
            continue
        _updates[device_id] = Update(stage="app", source=bundle.source, bundle=bundle, restored=True)


def drop(device_id: str) -> None:
    update = _updates.pop(device_id, None)
    if update is not None and update.task is not None:
        update.task.cancel()
    for ticket in [t for t, entry in _tickets.items() if entry[0] == device_id]:
        del _tickets[ticket]


def take(ticket: str) -> tuple[Update, Part] | None:
    entry = _tickets.pop(ticket, None)  # one use
    if entry is None or entry[3] <= time.monotonic():
        return None
    _, update, part, _ = entry
    update.started = True
    return update, part


async def stream(update: Update, part: Part) -> AsyncIterator[bytes]:
    async with await anyio.open_file(part.path, "rb") as file:  # reads in a thread: the event loop keeps serving
        while chunk := await file.read(CHUNK):
            update.sent += len(chunk)
            update.active_at = time.monotonic()
            if update.stage == "app" and update.sent >= part.size:
                update.finished_at = time.monotonic()
            yield chunk


async def fail(device_id: str, update: Update, code: str) -> None:
    update.error = code
    log.warning("firmware update of %s failed: %s", device_id, code)
    if update.stage not in PREPARING:  # nothing was stored for an update not yet sent
        await db.set_updating(device_id, None)


async def on_report(device_id: str, report: dict) -> None:
    update = _updates.get(device_id)
    if update is None or update.error or update.done or update.stage in PREPARING:
        return
    bundle = update.bundle
    now = time.monotonic()
    update.active_at = now
    if update.stage == "app" and not update.restored:
        if not update.started:
            if now - update.at > COMMAND_WAIT:
                await fail(device_id, update, "not_started")
            return
        # The board sends no reports while it downloads: a report here means the download was cut.
        if update.sent < update.size or not _rebooted(report, update.finished_at):
            await fail(device_id, update, "download_failed")
            return
    if update.stage == "app":
        if report["firmware"] != bundle.version:
            await fail(device_id, update, "interrupted" if update.restored else "rolled_back")
            return
        update.stage, update.ticket = "assets", None
    assets = report.get("assets")
    if assets == "":  # the board is still starting
        return
    if assets == bundle.assets.sha256:
        if update.restored:  # no message left for a restart that was repaired
            _updates.pop(device_id, None)
        else:
            update.done = True
        await db.set_updating(device_id, None)
        return
    if assets is None:
        await fail(device_id, update, "assets_failed")
        return
    # The board restarts for the assets: wait for the end of a conversation or of a timer, which would be lost.
    if live.session_of(device_id) is not None or report["timer"] is not None or report["ringing"]:
        return
    if update.ticket is not None and now - update.at < COMMAND_WAIT and not _rebooted(report, update.at):
        return
    if update.attempts >= ATTEMPTS:
        await fail(device_id, update, "assets_failed")
        return
    update.attempts += 1
    _command(device_id, update, "assets", bundle.assets, {})


async def view(device_id: str, report: dict | None) -> dict:
    update = _updates.get(device_id)
    stage = progress = source = None
    if in_progress(device_id) and update.stage not in PREPARING and time.monotonic() - update.active_at > NO_ANSWER:
        await fail(device_id, update, "no_answer")
    if in_progress(device_id):
        source = update.source
        if update.stage == "build":
            stage, progress = "build", update.percent
        elif update.stage == "fetch":
            stage = "fetch"  # a download has no known percentage
        else:
            stage = "restart" if update.stage == "app" and (update.restored or update.started and update.sent >= update.size) else update.stage
            progress = 100 if stage == "restart" else (update.sent * 100 // update.size if update.size else 0)
    return {
        "installed": report.get("firmware") if report else None,
        "needs_cable": report is not None and report.get("assets") is None,
        "stage": stage,
        "progress": progress,
        "source": source,
        "error": update and update.error,
        "log": update.log if update and update.error == "build_failed" else None,
        "done": bool(update and update.done),
    }
