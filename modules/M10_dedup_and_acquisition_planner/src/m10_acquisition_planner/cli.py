import argparse
from collections.abc import Sequence
from pathlib import Path

from m10_acquisition_planner.selftest.harness import run_m10_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m10")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M10 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    return run_m10_selftest(parsed.root, parsed.cache_root, parsed.report)
