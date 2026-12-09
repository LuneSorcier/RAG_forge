import argparse
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.selftest.harness import run_m02_selftest
from m02_runtime.selftest.log_checks import run_log_probe


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m02")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M02 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    probe = commands.add_parser("log-probe", help="Write numbered events to one run log")
    probe.add_argument("--root", type=Path, required=True)
    probe.add_argument("--events", type=int, default=20)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "self-test":
        return run_m02_selftest(parsed.root, parsed.cache_root, parsed.report)
    return run_log_probe(parsed.root, parsed.events)
