import sys
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m18_mcp_server.config_printer import format_client_config
from m18_mcp_server.contracts import MODULE_ID
from m18_mcp_server.selftest.harness import run_selftest_from_args
from m18_mcp_server.server import FastMCP, build_mcp_server, configure_silent_stdlib_logging

__all__ = ("FastMCP", "create_server", "main")

SERVE_VERB: str = "serve"
PRINT_CONFIG_VERB: str = "print-client-config"
SELF_TEST_VERB: str = "self-test"
USAGE_MESSAGE: str = "Usage: rag-forge-mcp [serve | print-client-config]\n"


def create_server(context: RuntimeContext) -> FastMCP:
    return build_mcp_server(context)


def _serve(repo_root: Path) -> int:
    configure_silent_stdlib_logging()
    request = RuntimeOpenRequest(repo_root=repo_root, process_kind="mcp")
    try:
        with open_runtime(request) as context:
            context.logger.event(MODULE_ID, "INFO", "mcp_serve_starting", {})
            server = create_server(context)
            server.run("stdio")
            context.logger.event(MODULE_ID, "INFO", "mcp_serve_stopped", {})
    except (ConfigInvalid, OSError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


def _print_client_config(repo_root: Path) -> int:
    request = RuntimeOpenRequest(repo_root=repo_root, process_kind="mcp")
    try:
        with open_runtime(request) as context:
            sys.stdout.write(format_client_config(context))
            sys.stdout.flush()
    except (ConfigInvalid, OSError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


def _run_cli(argv: Sequence[str]) -> int:
    if argv and argv[0] == SELF_TEST_VERB:
        return run_selftest_from_args(argv[1:])
    if argv == [SERVE_VERB]:
        return _serve(Path.cwd())
    if argv == [PRINT_CONFIG_VERB]:
        return _print_client_config(Path.cwd())
    sys.stderr.write(USAGE_MESSAGE)
    return 1


def main() -> None:
    raise SystemExit(_run_cli(sys.argv[1:]))


if __name__ == "__main__":
    main()
