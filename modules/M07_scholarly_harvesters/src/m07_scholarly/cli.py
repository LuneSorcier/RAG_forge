import argparse
from collections.abc import Sequence
from pathlib import Path

from m07_scholarly.recorder import record_scholarly_fixtures
from m07_scholarly.selftest.harness import run_m07_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m07")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M07 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    record = commands.add_parser(
        "record-fixtures", help="Record live scholarly fixtures (requires internet and keys)"
    )
    record.add_argument("--root", type=Path, default=Path.cwd())
    record.add_argument("--fixtures-dir", type=Path, default=None)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "record-fixtures":
        return record_scholarly_fixtures(parsed.root, parsed.fixtures_dir)
    return run_m07_selftest(parsed.root, parsed.cache_root, parsed.report)
