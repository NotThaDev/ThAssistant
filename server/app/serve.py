import os
import socket

import uvicorn

from app.boards import device_app
from app.main import app as main_app

MAIN_PORT = 8000
DEVICE_PORT = 8001


async def app(scope, receive, send) -> None:
    # Lifespan always goes to the main app: it opens the database and loads the models.
    # The module globals are read at call time, so tests can change DEVICE_PORT.
    if scope["type"] != "lifespan" and scope.get("server") and scope["server"][1] == DEVICE_PORT:
        await device_app(scope, receive, send)
    else:
        await main_app(scope, receive, send)


def main() -> None:
    sockets = []
    # Outside Docker, MAIN_HOST=127.0.0.1 keeps the web page off the home network.
    for host, port in ((os.environ.get("MAIN_HOST", "0.0.0.0"), MAIN_PORT), ("0.0.0.0", DEVICE_PORT)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sockets.append(sock)
    # Imported by name, so uvicorn loads this module's app; its state lives in app.main and app.boards.
    uvicorn.Server(uvicorn.Config("app.serve:app", ws="websockets")).run(sockets=sockets)


if __name__ == "__main__":
    main()
