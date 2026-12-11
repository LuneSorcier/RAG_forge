import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest, ScriptName
from m13_content_extractor.ocr_catalog import ALL_SCRIPTS, AVAILABLE_SCRIPTS
from m13_content_extractor.ocr_store import fetch_ocr_models
from m13_content_extractor.selftest.harness import run_m13_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m13")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_cmd = commands.add_parser("fetch-ocr-models", help="Download RapidOCR models")
    fetch_cmd.add_argument("--root", type=Path, default=None)
    fetch_cmd.add_argument("scripts", nargs="*")
    self_test = commands.add_parser("self-test", help="Run the M13 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    return parser


def _parse_scripts(raw_scripts: list[str]) -> frozenset[ScriptName] | None:
    if not raw_scripts:
        return AVAILABLE_SCRIPTS
    valid_map: dict[str, ScriptName] = {item: item for item in ALL_SCRIPTS}
    selected: set[ScriptName] = set()
    for item in raw_scripts:
        script = valid_map.get(item)
        if script is None:
            sys.stdout.write(f"Unknown writing system: {item}\n")
            return None
        selected.add(script)
    return frozenset(selected)


def _run_fetch(app_root: Path, raw_scripts: list[str]) -> int:
    scripts = _parse_scripts(raw_scripts)
    if scripts is None:
        return 1
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        report = fetch_ocr_models(context, scripts)
    sys.stdout.write(
        f"OCR models ready: installed={len(report.installed)}, "
        f"not_installed={len(report.not_installed)}, "
        f"unavailable={len(report.unavailable)}\n"
    )
    return 0


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "fetch-ocr-models":
        target_root = parsed.root if parsed.root is not None else Path.cwd()
        return _run_fetch(target_root, list(parsed.scripts))
    return run_m13_selftest(parsed.root, parsed.cache_root, parsed.report)
