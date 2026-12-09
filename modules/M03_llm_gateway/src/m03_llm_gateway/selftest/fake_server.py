import json
import socket
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from socketserver import ThreadingMixIn
from typing import Self
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer
from wsgiref.types import StartResponse, WSGIEnvironment

DEFAULT_SERVER_MODEL: str = "local-test-model"
HTTP_OK_STATUS: int = 200
HTTP_NO_CONTENT_STATUS: int = 204
SERVER_POLL_INTERVAL_SECONDS: float = 0.05


@dataclass(frozen=True)
class RecordedHttpRequest:
    method: str
    path: str
    authorization: str | None
    body_text: str
    openai_organization: str | None = None
    openai_project: str | None = None


@dataclass(frozen=True)
class ScriptedCompletion:
    content: str | None = None
    status_code: int = 200
    model: str = "local-test-model"
    delay_seconds: float = 0.0
    echo_auth_in_error: bool = False
    empty_choices: bool = False
    content_type: str = "application/json"
    raw_body: bytes | None = None


@dataclass(frozen=True)
class ScriptedModelsResponse:
    status_code: int = 200
    model: str = "local-test-model"
    delay_seconds: float = 0.0
    echo_auth_in_error: bool = False
    content_type: str = "application/json"
    raw_body: bytes | None = None


class _QuietWsgiHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingWsgiServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True


def allocate_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        address = probe.getsockname()
        return int(address[1])


def _status_line(status_code: int) -> str:
    try:
        phrase = HTTPStatus(status_code).phrase
    except ValueError:
        phrase = "Error"
    return f"{status_code} {phrase}"


def _read_request_body(environ: WSGIEnvironment) -> str:
    raw_length = str(environ.get("CONTENT_LENGTH") or "0")
    content_length = int(raw_length) if raw_length.isdigit() else 0
    if content_length <= 0:
        return ""
    stream = environ["wsgi.input"]
    return bytes(stream.read(content_length)).decode("utf-8", errors="replace")


def _build_error_payload(authorization: str | None, *, echo_auth: bool) -> bytes:
    message = f"Rejected authorization {authorization}" if echo_auth else "Upstream failure"
    return json.dumps({"error": {"message": message}}).encode("utf-8")


def _build_completion_payload(scripted: ScriptedCompletion, index: int) -> bytes:
    choices: list[dict[str, object]] = []
    if not scripted.empty_choices:
        choices.append(
            {
                "index": 0,
                "message": {"role": "assistant", "content": scripted.content},
                "finish_reason": "stop",
            }
        )
    body = {
        "id": f"chatcmpl-local-{index}",
        "object": "chat.completion",
        "created": 1700000000,
        "model": scripted.model,
        "choices": choices,
    }
    return json.dumps(body).encode("utf-8")


def _build_models_payload(model_name: str) -> bytes:
    body = {
        "object": "list",
        "data": [
            {
                "id": model_name,
                "object": "model",
                "created": 1700000000,
                "owned_by": "local",
            }
        ],
    }
    return json.dumps(body).encode("utf-8")


class LocalOpenAiServer:
    def __init__(
        self,
        completions: Sequence[ScriptedCompletion] = (),
        models_response: ScriptedModelsResponse | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._completions: list[ScriptedCompletion] = list(completions)
        self._models_response = models_response or ScriptedModelsResponse()
        self._requests: list[RecordedHttpRequest] = []
        self._completion_counter = 0
        self._stop_event = threading.Event()
        self._server = _ThreadingWsgiServer(("127.0.0.1", 0), _QuietWsgiHandler)
        self._server.set_app(self._handle_wsgi)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": SERVER_POLL_INTERVAL_SECONDS},
            daemon=True,
        )

    @property
    def base_url(self) -> str:
        port = int(self._server.server_address[1])
        return f"http://127.0.0.1:{port}/v1"

    @property
    def recorded_requests(self) -> tuple[RecordedHttpRequest, ...]:
        with self._lock:
            return tuple(self._requests)

    def reset_script(
        self,
        completions: Sequence[ScriptedCompletion] = (),
        models_response: ScriptedModelsResponse | None = None,
    ) -> None:
        with self._lock:
            self._completions = list(completions)
            self._models_response = models_response or ScriptedModelsResponse()
            self._requests.clear()

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        _ = args
        self._stop_event.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)

    def _record_request(self, environ: WSGIEnvironment) -> tuple[str, str, str | None]:
        method = str(environ.get("REQUEST_METHOD", "GET"))
        path = str(environ.get("PATH_INFO", "/"))
        raw_auth = environ.get("HTTP_AUTHORIZATION")
        authorization = str(raw_auth) if raw_auth is not None else None
        raw_org = environ.get("HTTP_OPENAI_ORGANIZATION")
        raw_proj = environ.get("HTTP_OPENAI_PROJECT")
        body_text = _read_request_body(environ)
        with self._lock:
            self._requests.append(
                RecordedHttpRequest(
                    method,
                    path,
                    authorization,
                    body_text,
                    openai_organization=str(raw_org) if raw_org is not None else None,
                    openai_project=str(raw_proj) if raw_proj is not None else None,
                )
            )
        return (method, path, authorization)

    def _handle_wsgi(
        self,
        environ: WSGIEnvironment,
        start_response: StartResponse,
    ) -> Iterable[bytes]:
        method, path, authorization = self._record_request(environ)
        if method == "GET" and path.endswith("/models"):
            status_code, content_type, payload = self._serve_models(authorization)
        elif method == "POST" and path.endswith("/chat/completions"):
            status_code, content_type, payload = self._serve_completion(authorization)
        else:
            status_code, content_type, payload = (
                404,
                "application/json",
                b'{"error": {"message": "Not found"}}',
            )
        headers = [
            ("Content-Type", content_type),
            ("Content-Length", str(len(payload))),
        ]
        start_response(_status_line(status_code), headers)
        return [payload]

    def _serve_models(self, authorization: str | None) -> tuple[int, str, bytes]:
        with self._lock:
            cfg = self._models_response
        if cfg.delay_seconds > 0:
            self._stop_event.wait(cfg.delay_seconds)
        if cfg.raw_body is not None:
            return (cfg.status_code, cfg.content_type, cfg.raw_body)
        if cfg.status_code == HTTP_NO_CONTENT_STATUS:
            return (cfg.status_code, cfg.content_type, b"")
        if cfg.status_code != HTTP_OK_STATUS:
            payload = _build_error_payload(authorization, echo_auth=cfg.echo_auth_in_error)
            return (cfg.status_code, cfg.content_type, payload)
        return (HTTP_OK_STATUS, cfg.content_type, _build_models_payload(cfg.model))

    def _serve_completion(self, authorization: str | None) -> tuple[int, str, bytes]:
        with self._lock:
            self._completion_counter += 1
            call_index = self._completion_counter
            scripted = (
                self._completions.pop(0)
                if self._completions
                else ScriptedCompletion(status_code=500)
            )
        if scripted.delay_seconds > 0:
            self._stop_event.wait(scripted.delay_seconds)
        if scripted.raw_body is not None:
            return (scripted.status_code, scripted.content_type, scripted.raw_body)
        if scripted.status_code == HTTP_NO_CONTENT_STATUS:
            return (scripted.status_code, scripted.content_type, b"")
        if scripted.status_code != HTTP_OK_STATUS:
            payload = _build_error_payload(authorization, echo_auth=scripted.echo_auth_in_error)
            return (scripted.status_code, scripted.content_type, payload)
        return (
            HTTP_OK_STATUS,
            scripted.content_type,
            _build_completion_payload(scripted, call_index),
        )
