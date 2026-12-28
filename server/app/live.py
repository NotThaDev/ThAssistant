"""What each connected board sent and is waiting for, kept in memory: it is refreshed within seconds after a restart."""
import asyncio
import time

HOLD_SECONDS = 8  # the board's request is answered before the 10 s that Docker gives on stop
COMMAND_TTL = 15  # a command or text not picked up by then is dropped, so the board never wakes by itself later
ONLINE_SECONDS = 25


class Live:
    def __init__(self) -> None:
        self.report: dict | None = None
        self.reported_at = 0.0
        self.commands: dict[str, tuple[object, float]] = {}
        self.text: str | None = None
        self.text_at = 0.0
        self.event = asyncio.Event()
        self.waiter: object | None = None  # the ticket of the request being held
        self.session = None  # the open Session, if any


_devices: dict[str, Live] = {}


def _live(device_id: str) -> Live:
    return _devices.setdefault(device_id, Live())


def queue(device_id: str, commands: dict) -> None:
    live = _live(device_id)
    now = time.monotonic()
    for key, value in commands.items():
        live.commands[key] = (value, now)
        if key == "wake":
            live.commands.pop("sleep", None)
        elif key == "sleep":
            live.commands.pop("wake", None)
    live.event.set()


def online(device_id: str) -> bool:
    live = _devices.get(device_id)
    if live is None:
        return False
    return live.waiter is not None or (live.report is not None and time.monotonic() - live.reported_at < ONLINE_SECONDS)


async def wait(device_id: str, report: dict) -> object:
    live = _live(device_id)
    live.report, live.reported_at = report, time.monotonic()
    ticket = live.waiter = object()
    live.event.set()  # frees an older request of the same board, which then gets no commands
    live.event.clear()
    try:
        # No await between the clear and this check: a command queued meanwhile is seen, not missed.
        if not live.commands:
            await asyncio.wait_for(live.event.wait(), HOLD_SECONDS)
    except TimeoutError:
        pass
    except BaseException:  # the board went away: its mark must not stay
        release(device_id, ticket)
        raise
    return ticket


def release(device_id: str, ticket: object) -> None:
    live = _devices.get(device_id)
    if live is not None and live.waiter is ticket:
        live.waiter = None


def take(device_id: str, ticket: object) -> dict:
    live = _devices.get(device_id)
    if live is None or live.waiter is not ticket:  # freed by a newer request or by drop()
        return {}
    live.waiter = None
    now = time.monotonic()
    commands = {key: value for key, (value, at) in live.commands.items() if now - at <= COMMAND_TTL}
    live.commands.clear()
    return commands


def put_text(device_id: str, text: str) -> None:
    live = _live(device_id)
    live.text, live.text_at = text, time.monotonic()


def take_text(device_id: str) -> str | None:
    live = _devices.get(device_id)
    if live is None or live.text is None:
        return None
    text, live.text = live.text, None
    return text if time.monotonic() - live.text_at <= COMMAND_TTL else None


def drop(device_id: str) -> None:
    """The board was removed or paired again: forget its data and free its request, which writes nothing."""
    live = _devices.get(device_id)
    if live is None:
        return
    live.report = None
    live.commands.clear()
    live.text = None
    live.waiter = None
    live.event.set()


def register(device_id: str, session) -> None:
    _live(device_id).session = session  # the newest connection wins


def unregister(device_id: str, session) -> None:
    live = _devices.get(device_id)
    if live is not None and live.session is session:
        live.session = None


def session_of(device_id: str):
    live = _devices.get(device_id)
    return live.session if live is not None else None


def snapshot(device_id: str) -> dict | None:
    if not online(device_id):
        return None
    live = _devices[device_id]
    return {**live.report, "awake": live.session is not None}


def set_level(device_id: str, name: str, value: int) -> None:
    """A change of "volume" or "brightness" that worked: the last report can be 10 s old and would show the old value."""
    live = _devices.get(device_id)
    if live is not None and live.report is not None:
        live.report = {**live.report, name: value}
