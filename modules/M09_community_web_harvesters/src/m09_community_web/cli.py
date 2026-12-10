import argparse
from collections.abc import Sequence
from pathlib import Path

from m09_community_web.recorder import record_community_web_fixtures
from m09_community_web.selftest.harness import run_m09_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m09")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M09 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    record = commands.add_parser(
        "record-fixtures",
        help="Record live Stack Exchange, Reddit, Wikipedia and ddgs fixtures",
    )
    record.add_argument("--root", type=Path, default=Path.cwd())
    record.add_argument("--fixtures-dir", type=Path, default=None)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "record-fixtures":
        return record_community_web_fixtures(parsed.root, parsed.fixtures_dir)
    return run_m09_selftest(parsed.root, parsed.cache_root, parsed.report)
