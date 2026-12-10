import contextlib
import socketserver
import threading
from dataclasses import dataclass
from http import HTTPStatus
from typing import override
from urllib.parse import urlsplit

LOOPBACK_HOST: str = "127.0.0.1"
HEADER_END_LINES: frozenset[bytes] = frozenset({b"\r\n", b"\n", b""})
NORMAL_PAYLOAD: bytes = b"%PDF-1.4\nSample normal staged document payload for M11.\n%%EOF\n"
EXTENDED_PAYLOAD: bytes = b"%PDF-1.4\nExtended route staged document payload for M11.\n%%EOF\n"
HUGE_TOTAL_BYTES: int = 5242880
HUGE_CHUNK_BYTES: int = 32768
STALL_HOLD_SECONDS: float = 15.0
DRIP_STEP_SECONDS: float = 0.25
DRIP_MAX_STEPS: int = 30
EXPECTED_COOKIE_TOKEN: str = "m11-session-cookie-secret-987654"


@dataclass(frozen=True)
class RecordedHit:
    method: str
    path: str
    user_agent: str
    referer: str
    cookie: str


class StagingTestServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self) -> None:
        super().__init__((LOOPBACK_HOST, 0), StagingRequestHandler)
        self._lock = threading.Lock()
        self._hits: list[RecordedHit] = []
        self._huge_bytes_sent: int = 0
        self.stop_event = threading.Event()

    @property
    def port(self) -> int:
        return int(self.socket.getsockname()[1])

    @property
    def base_url(self) -> str:
        return f"http://{LOOPBACK_HOST}:{self.port}"

    def record_hit(self, hit: RecordedHit) -> int:
        with self._lock:
            self._hits.append(hit)
            return sum(1 for item in self._hits if item.path == hit.path)

    def add_huge_bytes(self, count: int) -> None:
        with self._lock:
            self._huge_bytes_sent += count

    def reset_huge_bytes(self) -> None:
        with self._lock:
            self._huge_bytes_sent = 0

    @property
    def huge_bytes_sent(self) -> int:
        with self._lock:
            return self._huge_bytes_sent

    def hits(self, path: str | None = None) -> tuple[RecordedHit, ...]:
        with self._lock:
            return tuple(hit for hit in self._hits if path is None or hit.path == path)

    def start(self) -> None:
        threading.Thread(
            target=self.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        ).start()

    def stop(self) -> None:
        self.stop_event.set()
        self.shutdown()
        self.server_close()


class StagingRequestHandler(socketserver.StreamRequestHandler):
    @override
    def handle(self) -> None:
        server = self.server
        hit = self._read_hit()
        if hit is None or not isinstance(server, StagingTestServer):
            return
        hit_index = server.record_hit(hit)
        with contextlib.suppress(OSError):
            self._dispatch(server, hit, hit_index)

    def _read_hit(self) -> RecordedHit | None:
        first_line = self.rfile.readline().decode("latin-1").split()
        if len(first_line) < 2:
            return None
        headers = self._read_headers()
        path = urlsplit(first_line[1]).path
        return RecordedHit(
            method=first_line[0],
            path=path,
            user_agent=headers.get("user-agent", ""),
            referer=headers.get("referer", ""),
            cookie=headers.get("cookie", ""),
        )

    def _read_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        line = self.rfile.readline()
        while line not in HEADER_END_LINES:
            name, _, value = line.decode("latin-1").partition(":")
            headers[name.strip().lower()] = value.strip()
            line = self.rfile.readline()
        return headers

    def _dispatch(
        self,
        server: StagingTestServer,
        hit: RecordedHit,
        hit_index: int,
    ) -> None:
        if hit.path == "/normal.pdf":
            self._send_bytes(200, "application/pdf", NORMAL_PAYLOAD)
        elif hit.path == "/huge.bin":
            self._stream_huge(server, include_length=False)
        elif hit.path == "/huge-declared.bin":
            self._stream_huge(server, include_length=True)
        elif hit.path == "/stalled.pdf":
            server.stop_event.wait(timeout=STALL_HOLD_SECONDS)
        elif hit.path == "/drip.pdf":
            self._stream_drip(server)
        elif hit.path == "/flaky.pdf":
            self._handle_flaky(hit_index)
        else:
            self._dispatch_extended_and_redirects(hit)

    def _dispatch_extended_and_redirects(self, hit: RecordedHit) -> None:
        if hit.path == "/always-fail.pdf":
            self._send_bytes(500, "text/plain", b"server failure")
        elif hit.path == "/ext-redirect":
            self._handle_ext_redirect(hit)
        elif hit.path == "/ext-final.pdf":
            self._handle_ext_final(hit)
        elif hit.path == "/redirect-private":
            self._send_redirect("http://192.168.1.10/internal.pdf")
        elif hit.path == "/redirect-loop":
            self._send_redirect("/redirect-loop")
        else:
            self._send_bytes(404, "text/plain", b"not found")

    def _handle_flaky(self, hit_index: int) -> None:
        if hit_index == 1:
            self._send_bytes(503, "text/plain", b"temporarily unavailable")
            return
        self._send_bytes(200, "application/pdf", NORMAL_PAYLOAD)

    def _handle_ext_redirect(self, hit: RecordedHit) -> None:
        has_cookie = f"session_tok={EXPECTED_COOKIE_TOKEN}" in hit.cookie
        if not has_cookie or not hit.referer:
            self._send_bytes(403, "text/plain", b"missing session cookie or referer")
            return
        self._send_redirect("/ext-final.pdf")

    def _handle_ext_final(self, hit: RecordedHit) -> None:
        has_cookie = f"session_tok={EXPECTED_COOKIE_TOKEN}" in hit.cookie
        if not has_cookie:
            self._send_bytes(403, "text/plain", b"cookie lost across redirect")
            return
        self._send_bytes(200, "application/pdf", EXTENDED_PAYLOAD)

    def _send_bytes(self, status: int, content_type: str, payload: bytes) -> None:
        head = (
            f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "Connection: close\r\n\r\n"
        )
        self.wfile.write(head.encode("latin-1") + payload)
        self.wfile.flush()

    def _send_redirect(self, location: str) -> None:
        head = (
            "HTTP/1.1 302 Found\r\n"
            f"Location: {location}\r\n"
            "Content-Length: 0\r\n"
            "Connection: close\r\n\r\n"
        )
        self.wfile.write(head.encode("latin-1"))
        self.wfile.flush()

    def _stream_huge(self, server: StagingTestServer, *, include_length: bool) -> None:
        server.reset_huge_bytes()
        lines = [
            "HTTP/1.1 200 OK",
            "Content-Type: application/octet-stream",
            "Connection: close",
        ]
        if include_length:
            lines.append(f"Content-Length: {HUGE_TOTAL_BYTES}")
        head = "\r\n".join(lines) + "\r\n\r\n"
        self.wfile.write(head.encode("latin-1"))
        self.wfile.flush()
        chunk = b"X" * HUGE_CHUNK_BYTES
        remaining = HUGE_TOTAL_BYTES
        while remaining > 0 and not server.stop_event.is_set():
            piece = chunk if remaining >= HUGE_CHUNK_BYTES else b"X" * remaining
            self.wfile.write(piece)
            self.wfile.flush()
            server.add_huge_bytes(len(piece))
            remaining -= len(piece)

    def _stream_drip(self, server: StagingTestServer) -> None:
        head = "HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\nConnection: close\r\n\r\n"
        self.wfile.write(head.encode("latin-1"))
        self.wfile.flush()
        for _ in range(DRIP_MAX_STEPS):
            if server.stop_event.wait(timeout=DRIP_STEP_SECONDS):
                return
            self.wfile.write(b"0123456789abcdef")
            self.wfile.flush()
