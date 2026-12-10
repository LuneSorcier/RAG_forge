import json
from collections.abc import Callable
from functools import partial
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.polite_client import MODULE_ID
from m06_harvest_core.selftest.checks import (
    DAMAGED_SENTENCE,
    LANGUAGE_SENTENCE,
    LOOPBACK_SENTENCE,
    RATE_LIMIT_SENTENCE,
    REPLAY_SENTENCE,
    RETRY_SENTENCE,
    TIMEOUT_SENTENCE,
    UNCONFIGURED_SENTENCE,
    SelfTestCheck,
    check_damaged,
    check_languages,
    check_loopback_only,
    check_rate_limited,
    check_replay,
    check_retries,
    check_timeout,
    check_unconfigured,
    guarded_check,
)
from m06_harvest_core.selftest.lab import SelfTestLab, open_lab

TEST_KEY_SECRET: str = "RAG_FORGE_LLM_API_KEY"
FALLBACK_TEST_KEY: str = "m06-selftest-placeholder-key"

type PlannedCheck = tuple[str, Callable[[SelfTestLab], SelfTestCheck]]


def _planned_checks() -> tuple[PlannedCheck, ...]:
    return (
        (RATE_LIMIT_SENTENCE, check_rate_limited),
        (RETRY_SENTENCE, check_retries),
        (TIMEOUT_SENTENCE, check_timeout),
        (UNCONFIGURED_SENTENCE, check_unconfigured),
        (DAMAGED_SENTENCE, check_damaged),
        (REPLAY_SENTENCE, check_replay),
        (LANGUAGE_SENTENCE, check_languages),
        (LOOPBACK_SENTENCE, check_loopback_only),
    )


def _test_key(context: RuntimeContext) -> str:
    secret = context.secret(TEST_KEY_SECRET)
    return FALLBACK_TEST_KEY if secret is None else secret.get_secret_value()


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    lab = open_lab(context, _test_key(context))
    checks: list[SelfTestCheck] = []
    try:
        for sentence, probe in _planned_checks():
            check = guarded_check(sentence, partial(probe, lab))
            context.logger.event(
                MODULE_ID,
                "INFO" if check.passed else "ERROR",
                "selftest_check",
                {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
            )
            checks.append(check)
    finally:
        lab.close()
    return checks


def run_m06_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_checks(context)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
