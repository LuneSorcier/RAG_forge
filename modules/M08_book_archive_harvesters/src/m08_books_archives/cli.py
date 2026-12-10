import argparse
from collections.abc import Sequence
from pathlib import Path

from m08_books_archives.recorder import record_book_archive_fixtures
from m08_books_archives.selftest.harness import run_m08_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m08")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M08 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    record = commands.add_parser(
        "record-fixtures", help="Record live Open Library and Internet Archive fixtures"
    )
    record.add_argument("--root", type=Path, default=Path.cwd())
    record.add_argument("--fixtures-dir", type=Path, default=None)
    return parser


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "record-fixtures":
        return record_book_archive_fixtures(parsed.root, parsed.fixtures_dir)
    return run_m08_selftest(parsed.root, parsed.cache_root, parsed.report)
