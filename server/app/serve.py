import asyncio
import contextlib
import logging
import os
import socket
import tempfile

import uvicorn

from app import computers, live, tls
from app.boards import DeviceGuard, device_app
from app.computers import computer_app
from app.main import app as main_app

log = logging.getLogger(__name__)

MAIN_PORT = 8000
DEVICE_PORT = 8001
COMPUTER_PORT = 8002  # TLS, only the routes of the computers
computer_asgi = DeviceGuard(computer_app)


async def app(scope, receive, send) -> None:
    # Lifespan always goes to the main app: it opens the database and loads the models.
    # The module globals are read at call time, so tests can change DEVICE_PORT.
    if scope["type"] != "lifespan" and scope.get("server") and scope["server"][1] == DEVICE_PORT:
        await device_app(scope, receive, send)
    else:
        await main_app(scope, receive, send)


class _NoSignals(uvicorn.Server):
    # The main server owns the signals and stops this one.
    @contextlib.contextmanager
    def capture_signals(self):
        yield


class Server(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, computer: bool = False) -> None:
        super().__init__(config)
        self.computer = computer  # the second server on COMPUTER_PORT; main() only
        self._computer: _NoSignals | None = None
        self._computer_task: asyncio.Task | None = None

    def handle_exit(self, sig, frame) -> None:
        live.closing = True  # the status streams end, so they do not hold the stop
        super().handle_exit(sig, frame)

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)  # the lifespan opens the database first
        if self.computer:
            await self._start_computer()

    async def _start_computer(self) -> None:
        try:
            pems = await tls.server_certificate()
            if pems is None:
                return
            computers.certificate = tls.der(pems[0])
            with tempfile.TemporaryDirectory() as folder:
                paths = []
                for name, text in zip(("cert.pem", "key.pem"), pems):
                    path = os.path.join(folder, name)
                    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                        f.write(text)
                    paths.append(path)
                config = uvicorn.Config(
                    computer_asgi, host="0.0.0.0", port=COMPUTER_PORT, ssl_certfile=paths[0], ssl_keyfile=paths[1],
                    ws="websockets", ws_max_size=16384, lifespan="off", timeout_graceful_shutdown=1,
                )
                config.load()  # reads the files now, so they can be removed
            self._computer = _NoSignals(config)
            self._computer_task = asyncio.create_task(self._serve_computer(self._computer))
        except (Exception, SystemExit):  # SystemExit: uvicorn's answer to a port already in use
            log.exception("port %d is closed: the computers cannot connect", COMPUTER_PORT)

    @staticmethod
    async def _serve_computer(server: _NoSignals) -> None:
        try:
            await server.serve()
        except (Exception, SystemExit):
            log.exception("port %d stopped: the computers cannot connect", COMPUTER_PORT)

    async def shutdown(self, sockets=None) -> None:
        # The second server stops completely first; the main one then closes the database.
        if self._computer_task is not None:
            self._computer.should_exit = True
            done, _ = await asyncio.wait({self._computer_task}, timeout=2)
            if not done:
                self._computer_task.cancel()
        await super().shutdown(sockets=sockets)


def main() -> None:
    sockets = []
    # Outside Docker, MAIN_HOST=127.0.0.1 keeps the web page off the home network.
    for host, port in ((os.environ.get("MAIN_HOST", "0.0.0.0"), MAIN_PORT), ("0.0.0.0", DEVICE_PORT)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sockets.append(sock)
    # Imported by name, so uvicorn loads this module's app; its state lives in app.main and app.boards.
    # Safety net: a board's request is held up to 8 s, Docker kills the container after 10 s.
    config = uvicorn.Config("app.serve:app", ws="websockets", timeout_graceful_shutdown=8)
    Server(config, computer=True).run(sockets=sockets)


if __name__ == "__main__":
    main()
