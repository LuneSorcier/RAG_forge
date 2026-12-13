import asyncio
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress

import uvicorn
from fastapi import FastAPI

from m17_web_ui.contracts import LOOPBACK_HOST

START_WAIT_SECONDS: float = 15.0
MAX_PORT: int = 65535


class NoFreePortError(OSError):
    def __init__(self, first_port: int, attempts: int) -> None:
        super().__init__(f"No free port between {first_port} and {first_port + attempts}")


def bind_listener(first_port: int, attempts: int) -> socket.socket:
    for offset in range(attempts + 1):
        port = 0 if first_port == 0 else first_port + offset
        if port > MAX_PORT:
            break
        candidate = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            candidate.bind((LOOPBACK_HOST, port))
        except OSError:
            candidate.close()
            if first_port == 0:
                break
            continue
        candidate.listen(128)
        return candidate
    raise NoFreePortError(first_port, attempts)


def _server_for(app: FastAPI) -> uvicorn.Server:
    config = uvicorn.Config(app, log_config=None, access_log=False, lifespan="on")
    return uvicorn.Server(config)


def serve_until_stopped(app: FastAPI, listener: socket.socket) -> None:
    _server_for(app).run(sockets=[listener])


@contextmanager
def background_server(app: FastAPI, listener: socket.socket) -> Iterator[int]:
    server = _server_for(app)
    worker = threading.Thread(
        target=lambda: asyncio.run(server.serve(sockets=[listener])), daemon=True
    )
    worker.start()
    deadline = time.monotonic() + START_WAIT_SECONDS
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        yield int(listener.getsockname()[1])
    finally:
        server.should_exit = True
        worker.join(timeout=START_WAIT_SECONDS)
        with suppress(OSError):
            listener.close()
