import io
import json
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from pydantic import BaseModel

from m02_runtime.api import RuntimeContext
from m16_cli.contracts import ExitCode, SecretReader
from m16_cli.runner import CliRuntimeOptions, execute_cli
from m16_cli.terminal import ConsoleTerminal


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str
    passed: bool
    expected: str
    actual: str


def verdict(sentence: str, expected: str, actual: str) -> SelfTestCheck:
    return SelfTestCheck(
        sentence=sentence,
        passed=actual == expected,
        expected=expected,
        actual=actual,
    )


@dataclass(frozen=True)
class CliRunOutput:
    exit_code: ExitCode
    lines: tuple[str, ...]
    text: str


class CliLab:
    def __init__(self, context: RuntimeContext) -> None:
        self.context = context

    def run(
        self,
        argv: list[str],
        *,
        stdin_text: str = "",
        secret_reader: SecretReader | None = None,
    ) -> CliRunOutput:
        out_buf = io.StringIO()
        reader: SecretReader = secret_reader if secret_reader is not None else (lambda _prompt: "")
        terminal = ConsoleTerminal(io.StringIO(stdin_text), out_buf, reader)
        options = CliRuntimeOptions(
            terminal=terminal,
            repo_root=self.context.paths.repo_root,
            cache_root=self.context.paths.models_dir.parent,
            context=self.context,
        )
        exit_code = execute_cli(argv, options)
        text = out_buf.getvalue()
        lines = tuple(line for line in text.splitlines() if line.strip())
        return CliRunOutput(exit_code=exit_code, lines=lines, text=text)


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def _llm_models_app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
    _ = environ
    body = json.dumps({"object": "list", "data": []}).encode("utf-8")
    start_response(
        "200 OK",
        [("Content-Type", "application/json"), ("Content-Length", str(len(body)))],
    )
    return [body]


@contextmanager
def loopback_llm_server() -> Iterator[str]:
    server = make_server(
        "127.0.0.1",
        0,
        _llm_models_app,
        server_class=_ThreadingServer,
        handler_class=_QuietHandler,
    )
    worker = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    worker.start()
    try:
        yield f"http://127.0.0.1:{int(server.server_address[1])}/v1"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
