import contextlib
import socketserver
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import override
from urllib.parse import parse_qs, urlsplit

LOOPBACK_HOST: str = "127.0.0.1"
HEADER_END_LINES: frozenset[bytes] = frozenset({b"\r\n", b"\n", b""})


@dataclass(frozen=True)
class CannedAnswer:
    status: int
    body: str
    retry_after: str | None = None
    delay_seconds: float = 0.0


@dataclass(frozen=True)
class ServerHit:
    method: str
    path: str
    query: Mapping[str, str]
    client_host: str
    user_agent: str


type Router = Callable[[ServerHit], CannedAnswer]


class LoopbackServer(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, router: Router) -> None:
        super().__init__((LOOPBACK_HOST, 0), LoopbackHandler)
        self.router = router
        self._hits: list[ServerHit] = []
        self._lock = threading.Lock()

    @property
    def base_url(self) -> str:
        port = int(self.socket.getsockname()[1])
        return f"http://{LOOPBACK_HOST}:{port}"

    def remember(self, hit: ServerHit) -> None:
        with self._lock:
            self._hits.append(hit)

    def hits(self, path: str | None = None) -> tuple[ServerHit, ...]:
        with self._lock:
            return tuple(hit for hit in self._hits if path is None or hit.path == path)

    def start(self) -> None:
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


class LoopbackHandler(socketserver.StreamRequestHandler):
    @override
    def handle(self) -> None:
        server = self.server
        hit = self._read_hit()
        if hit is None or not isinstance(server, LoopbackServer):
            return
        server.remember(hit)
        answer = server.router(hit)
        if answer.delay_seconds > 0:
            time.sleep(answer.delay_seconds)
        with contextlib.suppress(OSError):
            self._write_answer(answer)

    def _read_hit(self) -> ServerHit | None:
        request_line = self.rfile.readline().decode("latin-1").split()
        if len(request_line) < 2:
            return None
        headers = self._read_headers()
        length = int(headers.get("content-length", "0") or "0")
        if length > 0:
            self.rfile.read(length)
        target = urlsplit(request_line[1])
        query = {name: values[0] for name, values in parse_qs(target.query).items()}
        return ServerHit(
            method=request_line[0],
            path=target.path,
            query=query,
            client_host=str(self.client_address[0]),
            user_agent=headers.get("user-agent", ""),
        )

    def _read_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        line = self.rfile.readline()
        while line not in HEADER_END_LINES:
            name, _, value = line.decode("latin-1").partition(":")
            headers[name.strip().lower()] = value.strip()
            line = self.rfile.readline()
        return headers

    def _write_answer(self, answer: CannedAnswer) -> None:
        payload = answer.body.encode("utf-8")
        lines = [
            f"HTTP/1.1 {answer.status} {HTTPStatus(answer.status).phrase}",
            "Content-Type: application/json; charset=utf-8",
            f"Content-Length: {len(payload)}",
            "Connection: close",
        ]
        if answer.retry_after is not None:
            lines.append(f"Retry-After: {answer.retry_after}")
        head = "\r\n".join(lines) + "\r\n\r\n"
        self.wfile.write(head.encode("latin-1") + payload)
        self.wfile.flush()
