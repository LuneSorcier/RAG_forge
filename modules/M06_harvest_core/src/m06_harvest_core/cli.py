import argparse
from collections.abc import Sequence
from pathlib import Path

from m06_harvest_core.selftest.harness import run_m06_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m06")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M06 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    return run_m06_selftest(parsed.root, parsed.cache_root, parsed.report)
