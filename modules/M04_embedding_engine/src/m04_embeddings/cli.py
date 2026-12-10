import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingModelUnavailable
from m04_embeddings.factory import fetch_model
from m04_embeddings.model_store import fastembed_cache_dir
from m04_embeddings.selftest.harness import run_m04_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m04")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_cmd = commands.add_parser("fetch-model", help="Download the embedding model once")
    fetch_cmd.add_argument("--root", type=Path, default=None)
    fetch_cmd.add_argument("--model-id", default=None)
    self_test = commands.add_parser("self-test", help="Run the M04 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    return parser


def _run_fetch(app_root: Path, model_id: str | None) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    try:
        with open_runtime(request) as context:
            sys.stdout.write(f"Downloading into {fastembed_cache_dir(context.paths)}\n")
            fetch_model(context, model_id)
    except (EmbeddingModelUnavailable, ConfigInvalid, OSError) as error:
        sys.stdout.write(f"FAILED: {error}\n")
        return 1
    sys.stdout.write("PASS: the embedding model is ready\n")
    return 0


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "fetch-model":
        target_root = parsed.root if parsed.root is not None else Path.cwd()
        return _run_fetch(target_root, parsed.model_id)
    return run_m04_selftest(parsed.root, parsed.cache_root, parsed.report)
