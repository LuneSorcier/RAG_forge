import threading
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

LOOPBACK_HOST: str = "127.0.0.1"
DEMO_PATH_PREFIX: str = "/demo-kit/"
POLL_INTERVAL_SECONDS: float = 0.05


@dataclass(frozen=True)
class DemoFile:
    body: bytes
    content_type: str


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class DemoFileApp:
    def __init__(self, files: Mapping[str, DemoFile]) -> None:
        self._files = {f"{DEMO_PATH_PREFIX}{name}": item for name, item in files.items()}

    def __call__(self, environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
        found = self._files.get(str(environ.get("PATH_INFO", "")))
        if found is None:
            status = HTTPStatus.NOT_FOUND
            start_response(f"{status.value} {status.phrase}", [("Content-Type", "text/plain")])
            return [b"not found"]
        headers = [("Content-Type", found.content_type), ("Content-Length", str(len(found.body)))]
        start_response(f"{HTTPStatus.OK.value} {HTTPStatus.OK.phrase}", headers)
        return [found.body]


def demo_url(port: int, name: str) -> str:
    return f"http://{LOOPBACK_HOST}:{port}{DEMO_PATH_PREFIX}{name}"


@contextmanager
def serve_demo_files(files: Mapping[str, DemoFile]) -> Iterator[int]:
    server = make_server(
        LOOPBACK_HOST,
        0,
        DemoFileApp(files),
        server_class=_ThreadingServer,
        handler_class=_QuietHandler,
    )
    worker = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": POLL_INTERVAL_SECONDS}, daemon=True
    )
    worker.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
