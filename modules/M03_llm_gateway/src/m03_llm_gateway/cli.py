import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m03_llm_gateway.openai_gateway import MODULE_ID, OpenAiCompatibleGateway, build_gateway
from m03_llm_gateway.selftest.harness import run_m03_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m03")
    commands = parser.add_subparsers(dest="command", required=True)
    ping_cmd = commands.add_parser("ping", help="Check live reachability of the configured LLM")
    ping_cmd.add_argument("--root", type=Path, default=None)
    self_test = commands.add_parser("self-test", help="Run the M03 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    return parser


def _probe_ping_with_runtime(app_root: Path) -> bool:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        try:
            gateway = build_gateway(context)
        except ConfigInvalid as error:
            context.logger.event(
                MODULE_ID,
                "ERROR",
                "ping_config_invalid",
                {"section": error.section, "field": error.field},
            )
            return False
        try:
            return gateway.ping()
        finally:
            if isinstance(gateway, OpenAiCompatibleGateway):
                gateway.close()


def _run_ping(app_root: Path) -> int:
    try:
        reachable = _probe_ping_with_runtime(app_root)
    except (ConfigInvalid, OSError):
        reachable = False
    sys.stdout.write("PASS\n" if reachable else "DEGRADED\n")
    return 0 if reachable else 1


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "ping":
        target_root = parsed.root if parsed.root is not None else Path.cwd()
        return _run_ping(target_root)
    return run_m03_selftest(parsed.root, parsed.cache_root, parsed.report)
