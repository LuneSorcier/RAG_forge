import argparse
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m12_extended_access.browser_install import install_with_logging
from m12_extended_access.demo import run_demo_handoff
from m12_extended_access.selftest.harness import run_m12_selftest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-m12")
    commands = parser.add_subparsers(dest="command", required=True)
    self_test = commands.add_parser("self-test", help="Run the M12 acceptance self-test")
    self_test.add_argument("--root", type=Path, required=True)
    self_test.add_argument("--cache-root", type=Path, default=None)
    self_test.add_argument("--report", type=Path, required=True)
    install = commands.add_parser("install-browser", help="Download Chromium for Playwright")
    install.add_argument("--root", type=Path, default=None)
    demo = commands.add_parser("demo-handoff", help="Show a Visible Browser Handoff")
    demo.add_argument("--root", type=Path, default=None)
    return parser


def _install(app_root: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        report = install_with_logging(context)
    print(report.detail, flush=True)
    return 0 if report.ok else 1


def run_cli(arguments: Sequence[str] | None = None) -> int:
    parsed = _build_parser().parse_args(arguments)
    if parsed.command == "self-test":
        return run_m12_selftest(parsed.root, parsed.cache_root, parsed.report)
    app_root = parsed.root if parsed.root is not None else Path.cwd()
    if parsed.command == "install-browser":
        return _install(app_root)
    return run_demo_handoff(app_root)
