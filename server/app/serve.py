import os
import socket

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse, RedirectResponse

from app import access, live
from app.access import HTTPS_PORT
from app.boards import device_app
from app.config import settings
from app.main import app as main_app

MAIN_PORT = 8000  # this computer only: Docker, or MAIN_HOST, keeps it off the network
DEVICE_PORT = 8001
NETWORK_PORT = 8080
CLOSED = "This page is not open to the network. Open it on the computer that runs Tha, at http://localhost:8000."

local_app = TrustedHostMiddleware(main_app, allowed_hosts=["localhost", "127.0.0.1", "server"])


async def app(scope, receive, send) -> None:
    # Lifespan always goes to the main app: it opens the database and loads the models.
    if scope["type"] == "lifespan":
        return await main_app(scope, receive, send)
    # The port decides, never the Host header: a device on the network can write any name there.
    # The module globals are read at call time, so tests can change them.
    port = scope["server"][1] if scope.get("server") else None
    if port == DEVICE_PORT:
        await device_app(scope, receive, send)
    elif port == MAIN_PORT:
        await local_app({**scope, "access": "local"}, receive, send)
    elif port in (NETWORK_PORT, HTTPS_PORT):
        await _from_network({**scope, "access": "network" if port == NETWORK_PORT else "https"}, receive, send)
    else:
        await _refuse(scope, receive, send)


async def _from_network(scope, receive, send) -> None:
    if access.allowed(scope["access"]):
        # One address is enough for the page and the board.
        await (device_app if scope["path"].startswith("/xiaozhi/") else main_app)(scope, receive, send)
    elif (scope["access"] == "network" and access.allowed("https") and scope["type"] == "http"
          and scope["method"] in ("GET", "HEAD") and not scope["path"].startswith("/xiaozhi/")):
        # To the saved name, never the one in the request. Not permanent: the user can go back to Local.
        query = scope.get("query_string", b"").decode("latin-1")
        url = access.https_url(scope["path"]) + (f"?{query}" if query else "")
        await RedirectResponse(url, status_code=307)(scope, receive, send)
    else:
        await _refuse(scope, receive, send)


async def _refuse(scope, receive, send) -> None:
    if scope["type"] == "websocket":
        await receive()  # the handshake request, then close before accept
        await send({"type": "websocket.close"})
    else:
        await PlainTextResponse(CLOSED, status_code=403)(scope, receive, send)


class Server(uvicorn.Server):
    def handle_exit(self, sig, frame) -> None:
        live.closing = True  # the status streams end, so they do not hold the stop
        access.stop_soon()
        super().handle_exit(sig, frame)


def main() -> None:
    sockets = []
    # Port 8000 has routes without a password: only the image, where Docker protects it, listens on every address.
    for host, port in ((os.environ.get("MAIN_HOST") or "127.0.0.1", MAIN_PORT), ("0.0.0.0", DEVICE_PORT),
                       ("0.0.0.0", NETWORK_PORT)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sockets.append(sock)
    # Imported by name, so uvicorn loads this module's app; its state lives in app.main and app.boards.
    # Safety net: a board's request is held up to 8 s, Docker kills the container after 10 s.
    Server(uvicorn.Config("app.serve:app", ws="websockets", timeout_graceful_shutdown=8)).run(sockets=sockets)


if __name__ == "__main__":
    main()
