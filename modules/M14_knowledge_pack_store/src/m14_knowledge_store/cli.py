import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m14_knowledge_store.contracts import HybridQueryRequest, PackStoreUnavailable
from m14_knowledge_store.packs import engine_factory_for, pack_dir_for
from m14_knowledge_store.reader import open_reader
from m14_knowledge_store.selftest.harness import run_m14_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m14")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M14 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    search = commands.add_parser("search", help="Search one knowledge pack and print JSON")
    search.add_argument("--root", type=Path, required=True)
    search.add_argument("--slug", required=True)
    search.add_argument("--query", required=True)
    return parser


def _run_search(app_root: Path, topic_slug: str, query_text: str) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    try:
        with open_runtime(request) as context:
            reader = open_reader(
                context, pack_dir_for(context, topic_slug), engine_factory_for(context)
            )
            response = reader.search(HybridQueryRequest(query_text=query_text))
    except PackStoreUnavailable as error:
        sys.stdout.write(json.dumps({"error": error.message}) + "\n")
        return 1
    sys.stdout.write(response.model_dump_json() + "\n")
    return 0


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "search":
        return _run_search(parsed.root, parsed.slug, parsed.query)
    return run_m14_selftest(parsed.root, parsed.cache_root, parsed.report)
