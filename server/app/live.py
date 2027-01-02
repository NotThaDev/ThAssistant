"""What each connected board sent and is waiting for, kept in memory: it is refreshed within seconds after a restart."""
import asyncio
import time
from collections import deque
from contextlib import contextmanager

HOLD_SECONDS = 8  # the board's request is answered before the 10 s that Docker gives on stop
WATCHED_SECONDS = 1.5  # hold while a Status page is open: a new report about every 2 seconds
COMMAND_TTL = 15  # a command or text not picked up by then is dropped, so the board never wakes by itself later
ONLINE_SECONDS = 25
SAMPLE_SECONDS = 300
SAVE_SECONDS = 30  # how often the last report and samples go to the database
PRIVATE = ("ssid", "ip")  # never stored: network names and addresses

_pages = 0  # open Status pages
closing = False  # the server is stopping: the streams must end


class Live:
    def __init__(self) -> None:
        self.report: dict | None = None
        self.reported_at = float("-inf")
        self.restored = False  # the saved state was read from the database after a start
        self.saved_at = 0.0
        self.commands: dict[str, tuple[object, float]] = {}
        self.text: str | None = None
        self.text_at = 0.0
        self.event = asyncio.Event()
        self.waiter: object | None = None  # the ticket of the request being held
        self.session = None  # the open Session, if any
        self.samples: deque = deque(maxlen=300)  # (unix time, rssi, temperature, heap_free)


_devices: dict[str, Live] = {}


def _live(device_id: str) -> Live:
    return _devices.setdefault(device_id, Live())


@contextmanager
def watch():
    """An open Status page: the boards report faster while there is one."""
    global _pages
    _pages += 1
    for live in _devices.values():
        live.event.set()  # frees the held request, so the faster pace starts now
    try:
        yield
    finally:
        _pages -= 1


def needs_restore(device_id: str) -> bool:
    live = _devices.get(device_id)
    return live is None or not live.restored


def restore(device_id: str, state: dict | None) -> None:
    live = _live(device_id)
    if live.restored:
        return
    live.restored = True
    if state is not None and live.report is None:
        live.report = state["report"]
        live.samples = deque([tuple(s) for s in state["samples"]] + list(live.samples), maxlen=live.samples.maxlen)


def state_to_save(device_id: str) -> dict | None:
    live = _devices.get(device_id)
    if live is None or live.report is None or time.monotonic() - live.saved_at < SAVE_SECONDS:
        return None
    live.saved_at = time.monotonic()
    report = {key: value for key, value in live.report.items() if key not in PRIVATE}
    return {"report": report, "samples": [list(sample) for sample in live.samples]}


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
    live.samples.append((int(time.time()), report.get("rssi"), report.get("temperature"), report.get("heap_free")))
    ticket = live.waiter = object()
    live.event.set()  # frees an older request of the same board, which then gets no commands
    live.event.clear()
    try:
        # No await between the clear and this check: a command queued meanwhile is seen, not missed.
        if not live.commands:
            await asyncio.wait_for(live.event.wait(), WATCHED_SECONDS if _pages else HOLD_SECONDS)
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


def report_of(device_id: str) -> dict | None:
    live = _devices.get(device_id)
    return None if live is None else live.report


def last(device_id: str) -> dict | None:
    live = _devices.get(device_id)
    if live is None or live.report is None or online(device_id):
        return None
    return {key: value for key, value in live.report.items() if key not in PRIVATE}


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
    live.samples.clear()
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


def samples(device_id: str) -> list:
    live = _devices.get(device_id)
    if live is None:
        return []
    if not live.samples:
        return []
    since = live.samples[-1][0] - SAMPLE_SECONDS  # the window ends at the newest sample: an offline board keeps its chart
    return [sample for sample in live.samples if sample[0] >= since]


def snapshot(device_id: str) -> dict | None:
    if not online(device_id):
        return None
    live = _devices[device_id]
    return {**live.report, "state": live.session.state if live.session else "waiting"}


def set_level(device_id: str, name: str, value: int) -> None:
    """A change of "volume" or "brightness" that worked: the last report can be 10 s old and would show the old value."""
    live = _devices.get(device_id)
    if live is not None and live.report is not None:
        live.report = {**live.report, name: value}
