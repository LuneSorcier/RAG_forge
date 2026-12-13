import dataclasses
import json
import tempfile
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlunsplit
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, JsonValue
from m11_staging_guard.contracts import AcquisitionTarget, DestinationPolicy, DownloadLimits
from m15_pipeline.demo.content import HYBRID_PAGE
from m15_pipeline.demo.pdf import build_text_pdf

LOOPBACK_HOST: str = "127.0.0.1"
PORTAL_DOI: str = "10.5555/rag-forge-m15-portal"
PORTAL_FORM: str = (
    "<form action='/portal/search'><input type='search' name='request'>"
    "<button type='submit'>Find</button></form>"
)
RESULT_LINK: str = "<a href='/files/paper.pdf'>Download PDF</a>"
HTML_TYPE: str = "text/html; charset=utf-8"
PORTAL_ADAPTER: str = "academic_portal"
PAGE_TIMEOUT_SECONDS: int = 5
HANDOFF_TIMEOUT_SECONDS: int = 3
LAB_USER_AGENT: str = "RAG-Forge/1.0 (m15-selftest)"

type HeaderList = list[tuple[str, str]]


def _html(body: str) -> bytes:
    return f"<!doctype html><html><body>{body}</body></html>".encode()


def _search_page(query: str) -> bytes:
    asked = parse_qs(query).get("request", [""])[0].strip()
    return _html(RESULT_LINK if asked == PORTAL_DOI else "<p>No results</p>")


def _route(path: str, query: str) -> tuple[HTTPStatus, HeaderList, bytes]:
    code, body, kind = HTTPStatus.NOT_FOUND, _html("<p>Not found</p>"), HTML_TYPE
    if path == "/portal":
        code, body = HTTPStatus.OK, _html(PORTAL_FORM)
    elif path == "/portal/search":
        code, body = HTTPStatus.OK, _search_page(query)
    elif path.startswith("/files/"):
        code, body, kind = HTTPStatus.OK, build_text_pdf((HYBRID_PAGE,)), "application/pdf"
    elif path == "/down":
        code, body = HTTPStatus.SERVICE_UNAVAILABLE, _html("<p>Down</p>")
    return code, [("Content-Type", kind)], body


def _portal_app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
    code, headers, payload = _route(
        str(environ.get("PATH_INFO", "/")), str(environ.get("QUERY_STRING", ""))
    )
    headers.append(("Content-Length", str(len(payload))))
    start_response(f"{code.value} {code.phrase}", headers)
    return [payload]


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


@dataclasses.dataclass(frozen=True)
class PortalLab:
    context: RuntimeContext
    port: int
    lab_root: Path

    def url(self, path: str) -> str:
        return urlunsplit(("http", f"{LOOPBACK_HOST}:{self.port}", path, "", ""))

    def policy(self) -> DestinationPolicy:
        return DestinationPolicy(user_agent=LAB_USER_AGENT, allowed_loopback_ports=(self.port,))

    def scenario(self, name: str, base_path: str) -> RuntimeContext:
        root = (self.lab_root / name).resolve()
        config_dir = root / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        manifest = self.context.paths.selectors_manifest_file.read_text(encoding="utf-8")
        (config_dir / "selectors.yaml").write_text(manifest, encoding="utf-8")
        config_text = json.dumps(_sources_config(self.url(base_path)), indent=2)
        (config_dir / "extended_sources_config.yaml").write_text(config_text, encoding="utf-8")
        return _scenario_context(self.context, root)


def _sources_config(base_url: str) -> dict[str, JsonValue]:
    entry: dict[str, JsonValue] = {
        "enabled": True,
        "adapter": PORTAL_ADAPTER,
        "base_url": base_url,
        "fallback_urls": [],
        "supported_identifiers": ["doi"],
    }
    return {
        "schema_version": "1.0",
        "enabled": True,
        "request_delay_seconds": {"min": 0.0, "max": 0.1},
        "health_check_timeout_seconds": PAGE_TIMEOUT_SECONDS,
        "human_handoff_timeout_seconds": HANDOFF_TIMEOUT_SECONDS,
        "sources": {"portal": entry},
    }


def _scenario_context(context: RuntimeContext, root: Path) -> RuntimeContext:
    config_dir = root / "config"
    paths = dataclasses.replace(
        context.paths,
        repo_root=root,
        config_dir=config_dir,
        extended_sources_config_file=config_dir / "extended_sources_config.yaml",
        extended_sources_mirrors_file=config_dir / "extended_sources_mirrors.txt",
        selectors_manifest_file=config_dir / "selectors.yaml",
        selectors_local_file=config_dir / "selectors.local.yaml",
    )
    return dataclasses.replace(context, paths=paths)


@contextmanager
def open_portal_lab(context: RuntimeContext) -> Iterator[PortalLab]:
    server = make_server(
        LOOPBACK_HOST, 0, _portal_app, server_class=_ThreadingServer, handler_class=_QuietHandler
    )
    worker = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    worker.start()
    try:
        with tempfile.TemporaryDirectory(prefix="m15-portal-lab-") as lab_dir:
            yield PortalLab(context, int(server.server_address[1]), Path(lab_dir))
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


def portal_target() -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"doi:{PORTAL_DOI}"),
        source_kind="academic_paper",
        title="M15 portal test paper",
        doi=PORTAL_DOI,
    )


def portal_limits() -> DownloadLimits:
    return DownloadLimits(max_bytes=1048576, timeout_seconds=10.0, max_attempts=1)
