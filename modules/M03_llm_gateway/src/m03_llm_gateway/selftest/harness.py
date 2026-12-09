import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.openai_gateway import MODULE_ID
from m03_llm_gateway.selftest.checks import (
    EXHAUSTED_SENTENCE,
    NO_KEY_LEAK_SENTENCE,
    RETRY_SENTENCE,
    UNREACHABLE_SENTENCE,
    VALID_SENTENCE,
    SelfTestCheck,
    check_api_key_not_leaked,
    check_retry_succeeds,
    check_three_invalid_stop,
    check_unreachable_within_five_seconds,
    check_valid_answer,
    guarded_check,
)
from m03_llm_gateway.selftest.fake_server import LocalOpenAiServer


def _planned_checks(
    context: RuntimeContext,
    server: LocalOpenAiServer,
) -> list[tuple[str, Callable[[], SelfTestCheck]]]:
    return [
        (VALID_SENTENCE, lambda: check_valid_answer(context, server)),
        (RETRY_SENTENCE, lambda: check_retry_succeeds(context, server)),
        (EXHAUSTED_SENTENCE, lambda: check_three_invalid_stop(context, server)),
        (UNREACHABLE_SENTENCE, lambda: check_unreachable_within_five_seconds(context)),
        (NO_KEY_LEAK_SENTENCE, lambda: check_api_key_not_leaked(context, server)),
    ]


def _run_checks(context: RuntimeContext, server: LocalOpenAiServer) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(context, server):
        check = guarded_check(sentence, probe)
        context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def run_m03_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context, LocalOpenAiServer() as server:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_checks(context, server)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID,
            "INFO",
            "selftest_finished",
            {"passed": passed_count, "total": len(checks)},
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
