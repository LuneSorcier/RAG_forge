import secrets
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from fastapi import FastAPI

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import LOOPBACK_HOST, MODULE_ID, WebUiSettings
from m17_web_ui.selftest.harness import run_selftest_from_args
from m17_web_ui.server import NoFreePortError, bind_listener, serve_until_stopped

__all__ = ("create_app", "main")

SELF_TEST_VERB: str = "self-test"


def create_app(context: RuntimeContext) -> FastAPI:
    return assemble_app(context, secrets.token_urlsafe(32))


def _serve(context: RuntimeContext) -> int:
    settings = context.section("web_ui", WebUiSettings)
    try:
        listener = bind_listener(settings.port, settings.port_attempts)
    except NoFreePortError as error:
        context.logger.event(MODULE_ID, "ERROR", "web_no_free_port", {"error": str(error)})
        sys.stdout.write(f"{error}\n")
        return 1
    token = secrets.token_urlsafe(32)
    port = int(listener.getsockname()[1])
    address = f"http://{LOOPBACK_HOST}:{port}/?token={token}"
    context.logger.event(MODULE_ID, "INFO", "web_started", {"host": LOOPBACK_HOST, "port": port})
    sys.stdout.write(f"RAG Forge is running at {address}\n")
    sys.stdout.flush()
    if settings.auto_open_browser:
        webbrowser.open(address)
    serve_until_stopped(assemble_app(context, token), listener)
    return 0


def _run(argv: Sequence[str]) -> int:
    if argv and argv[0] == SELF_TEST_VERB:
        return run_selftest_from_args(argv[1:])
    request = RuntimeOpenRequest(repo_root=Path.cwd(), process_kind="web")
    try:
        with open_runtime(request) as context:
            return _serve(context)
    except (ConfigInvalid, OSError) as error:
        sys.stdout.write(f"{error}\n")
        return 1


def main() -> None:
    raise SystemExit(_run(sys.argv[1:]))


if __name__ == "__main__":
    main()
