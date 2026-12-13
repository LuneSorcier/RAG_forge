import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m18_mcp_server.contracts import MODULE_ID
from m18_mcp_server.selftest.checks import run_all_checks

REDACTION_PROBE_KEY: str = "RAG_FORGE_LLM_API_KEY"


def _log_redaction_probe(context: RuntimeContext) -> None:
    key = context.secret(REDACTION_PROBE_KEY)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "redaction_probe",
        {"name": REDACTION_PROBE_KEY, "value": key.get_secret_value() if key else None},
    )


def run_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _log_redaction_probe(context)
        checks = run_all_checks(context, cache_root)
        for check in checks:
            context.logger.event(
                MODULE_ID,
                "INFO" if check.passed else "ERROR",
                "selftest_check",
                {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
            )
        passed = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed == len(checks) else 1


def run_selftest_from_args(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="rag-forge-m18 self-test")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, default=None)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args(list(argv))
    return run_selftest(options.root, options.cache_root, options.report)
