import argparse
import json
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, ConfigInvalid, RuntimeOpenRequest
from m17_web_ui.contracts import MODULE_ID
from m17_web_ui.selftest.checks_build import (
    BUSY_SENTENCE,
    CANCEL_SENTENCE,
    DEMO_SENTENCE,
    HANDOFF_SENTENCE,
    REVIEW_SENTENCE,
    check_busy,
    check_cancel,
    check_demo_build,
    check_handoff_done,
    check_review_plan,
)
from m17_web_ui.selftest.checks_data import (
    SEARCH_SENTENCE,
    SETUP_SENTENCE,
    check_search,
    check_setup,
)
from m17_web_ui.selftest.checks_guard import (
    FOREIGN_SITE_SENTENCE,
    LOCAL_ONLY_SENTENCE,
    check_foreign_site,
    check_local_only,
)
from m17_web_ui.selftest.lab import SelfTestCheck, WebLab, open_web_lab

REDACTION_PROBE_KEY: str = "RAG_FORGE_LLM_API_KEY"

type PlannedCheck = tuple[str, Callable[[WebLab], SelfTestCheck]]


def _planned_checks() -> list[PlannedCheck]:
    return [
        (LOCAL_ONLY_SENTENCE, check_local_only),
        (DEMO_SENTENCE, check_demo_build),
        (REVIEW_SENTENCE, check_review_plan),
        (CANCEL_SENTENCE, check_cancel),
        (BUSY_SENTENCE, check_busy),
        (HANDOFF_SENTENCE, check_handoff_done),
        (SEARCH_SENTENCE, check_search),
        (FOREIGN_SITE_SENTENCE, check_foreign_site),
        (SETUP_SENTENCE, check_setup),
    ]


def _guarded(sentence: str, probe: Callable[[WebLab], SelfTestCheck], lab: WebLab) -> SelfTestCheck:
    try:
        return probe(lab)
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        ConfigInvalid,
        Cancelled,
        httpx.HTTPError,
        ValidationError,
    ) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def _log_redaction_probe(context: RuntimeContext) -> None:
    key = context.secret(REDACTION_PROBE_KEY)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "redaction_probe",
        {"name": REDACTION_PROBE_KEY, "value": key.get_secret_value() if key else None},
    )


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    with open_web_lab(context) as lab:
        for sentence, probe in _planned_checks():
            check = _guarded(sentence, probe, lab)
            context.logger.event(
                MODULE_ID,
                "INFO" if check.passed else "ERROR",
                "selftest_check",
                {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
            )
            checks.append(check)
    return checks


def run_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _log_redaction_probe(context)
        checks = _run_checks(context)
        passed = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed == len(checks) else 1


def run_selftest_from_args(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="rag-forge-m17 self-test")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, default=None)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args(list(argv))
    return run_selftest(options.root, options.cache_root, options.report)
