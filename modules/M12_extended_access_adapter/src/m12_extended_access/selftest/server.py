import threading
from collections import Counter
from collections.abc import Iterable
from http import HTTPStatus
from socketserver import ThreadingMixIn
from types import MappingProxyType
from urllib.parse import parse_qs, urlunsplit
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

LOOPBACK_HOST: str = "127.0.0.1"
TEST_DOI: str = "10.5555/rag-forge-m12-test"
TEST_ISBN: str = "9780000000002"
PAPER_PAYLOAD: bytes = b"%PDF-1.4\nM12 extended access test paper.\n%%EOF\n"
SESSION_COOKIE: str = "portal_session=m12-session-cookie-value; Path=/"
POLL_INTERVAL_SECONDS: float = 0.05

PORTAL_FORM: str = (
    "<form action='{action}'><input type='search' name='request'>"
    "<button type='submit'>Find</button></form>"
)
SIGNIN_FORM: str = (
    "<h1>Test sign-in page</h1><form action='/signin/submit' method='post'>"
    "<input type='password' name='secret_word' value='demo'>"
    "<button type='submit'>Sign in</button></form>"
)
STATIC_PAGES: MappingProxyType[str, str] = MappingProxyType(
    {
        "/portal": PORTAL_FORM.format(action="/portal/search"),
        "/empty": PORTAL_FORM.format(action="/empty/search"),
        "/empty/search": "<p>No results</p>",
        "/pattern": "<form action='/pattern/results'><input id='find-box' name='q'></form>",
        "/pattern/results": "<ul class='hits'><li><a href='/pattern/item/1'>Item</a></li></ul>",
        "/pattern/item/1": "<div class='mirror-list'><a href='/pattern/mirror/1'>Mirror</a></div>",
        "/pattern/mirror/1": "<a class='get-file' href='/files/book.pdf'>Get file</a>",
        "/signin": SIGNIN_FORM,
        "/signin/done": "<a href='/files/paper.pdf'>Download PDF</a>",
    }
)

type HeaderList = list[tuple[str, str]]

HTML_HEADERS: tuple[tuple[str, str], ...] = (("Content-Type", "text/html; charset=utf-8"),)


def loopback_url(port: int, path: str) -> str:
    return urlunsplit(("http", f"{LOOPBACK_HOST}:{port}", path, "", ""))


def _status(code: HTTPStatus) -> str:
    return f"{code.value} {code.phrase}"


def _html(body: str) -> bytes:
    return f"<!doctype html><html><body>{body}</body></html>".encode()


def _static_page(path: str) -> tuple[HTTPStatus, HeaderList, bytes]:
    if path == "/down":
        return HTTPStatus.SERVICE_UNAVAILABLE, list(HTML_HEADERS), _html("<p>Down</p>")
    if path in STATIC_PAGES:
        return HTTPStatus.OK, list(HTML_HEADERS), _html(STATIC_PAGES[path])
    return HTTPStatus.NOT_FOUND, list(HTML_HEADERS), _html("<p>Not found</p>")


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class PortalApp:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: Counter[str] = Counter()
        self.signed_in = threading.Event()

    def hits(self, path: str) -> int:
        with self._lock:
            return self._hits[path]

    def __call__(self, environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
        path = str(environ.get("PATH_INFO", "/"))
        with self._lock:
            self._hits[path] += 1
        code, headers, payload = self._route(environ, path)
        headers.append(("Content-Length", str(len(payload))))
        start_response(_status(code), headers)
        return [payload]

    def _route(self, environ: WSGIEnvironment, path: str) -> tuple[HTTPStatus, HeaderList, bytes]:
        if path == "/signin/done":
            self.signed_in.set()
        if path == "/signin/submit":
            return HTTPStatus.SEE_OTHER, [("Location", "/signin/done")], b""
        if path == "/portal/search":
            return self._portal_results(environ, list(HTML_HEADERS))
        if path.startswith("/files/"):
            return HTTPStatus.OK, [("Content-Type", "application/pdf")], PAPER_PAYLOAD
        return _static_page(path)

    def _portal_results(
        self, environ: WSGIEnvironment, html: HeaderList
    ) -> tuple[HTTPStatus, HeaderList, bytes]:
        query = parse_qs(str(environ.get("QUERY_STRING", "")))
        if query.get("request", [""])[0].strip() != TEST_DOI:
            return HTTPStatus.OK, html, _html("<p>No results</p>")
        headers = [*html, ("Set-Cookie", SESSION_COOKIE)]
        return HTTPStatus.OK, headers, _html("<a href='/files/paper.pdf'>Download PDF</a>")


class PortalTestServer:
    def __init__(self) -> None:
        self.app = PortalApp()
        self._server = make_server(
            LOOPBACK_HOST, 0, self.app, server_class=_ThreadingServer, handler_class=_QuietHandler
        )

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def url(self, path: str) -> str:
        return loopback_url(self.port, path)

    def hits(self, path: str) -> int:
        return self.app.hits(path)

    def start(self) -> None:
        threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": POLL_INTERVAL_SECONDS},
            daemon=True,
        ).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
