import getpass
import io
import json
import sys
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import ConfigureLlmCommand
from m16_cli import api
from m16_cli.contracts import CliUsageError
from m16_cli.init_prompt import collect_init_command
from m16_cli.terminal import FakeTerminal


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def _llm_models_app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
    _ = environ
    body = json.dumps({"object": "list", "data": []}).encode("utf-8")
    start_response(
        "200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
    )
    return [body]


@contextmanager
def _loopback_llm() -> Iterator[str]:
    server = make_server(
        "127.0.0.1", 0, _llm_models_app, server_class=_ThreadingServer, handler_class=_QuietHandler
    )

    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{int(server.server_address[1])}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_collect_init_command_variants(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli")) as ctx:
        cmd_default = collect_init_command(FakeTerminal(lines=("", ""), secrets=("",)), ctx.logger)
        assert cmd_default == ConfigureLlmCommand(
            preset="ollama_local", base_url=None, model="qwen2.5:14b", api_key=None
        )

        cmd_custom = collect_init_command(
            FakeTerminal(
                lines=("custom", "http://127.0.0.1:9999/v1", "my-model"),
                secrets=("sk-UNIT-INIT-999",),
            ),
            ctx.logger,
        )
        assert cmd_custom.preset == "custom"
        assert cmd_custom.base_url == "http://127.0.0.1:9999/v1"
        assert cmd_custom.model == "my-model"
        assert cmd_custom.api_key is not None
        assert cmd_custom.api_key.get_secret_value() == "sk-UNIT-INIT-999"

        with pytest.raises(CliUsageError, match="preset must be"):
            collect_init_command(FakeTerminal(lines=("bad",)), ctx.logger)
        with pytest.raises(CliUsageError, match="model must not be empty"):
            collect_init_command(FakeTerminal(lines=("openai", "")), ctx.logger)
        with pytest.raises(CliUsageError, match="base_url must not be empty"):
            collect_init_command(FakeTerminal(lines=("custom", "")), ctx.logger)


def test_run_cli_init_saves_settings_and_redacts_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "config").mkdir()
    secret_key = "sk-M16-TEST-INIT-1234"
    with _loopback_llm() as base_url:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(sys, "stdin", io.StringIO(f"custom\n{base_url}\ntest-model\n"))
        out = io.StringIO()
        monkeypatch.setattr(sys, "stdout", out)
        monkeypatch.setattr(getpass, "getpass", lambda _prompt: secret_key)
        exit_code = api.run_cli(["init"])

    assert exit_code == 0
    stdout_text = out.getvalue()
    assert stdout_text.strip().splitlines()[-1] == "status: completed"
    assert secret_key not in stdout_text
    assert secret_key in (tmp_path / "config" / "secrets.env").read_text(encoding="utf-8")
    for log_file in (tmp_path / "app-runtime-logs").rglob("*.jsonl"):
        assert secret_key not in log_file.read_text(encoding="utf-8")
