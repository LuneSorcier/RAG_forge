import json
from functools import partial
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings
from m09_community_web.fixtures_spec import resolve_fixtures_dir
from m09_community_web.parsing import MODULE_ID
from m09_community_web.selftest.checks_community import (
    PORTUGUESE_SO_SENTENCE,
    REDDIT_OK_SENTENCE,
    REDDIT_SKIP_SENTENCE,
    STACK_EXCHANGE_SENTENCE,
    WIKIPEDIA_JA_SENTENCE,
    SelfTestCheck,
    SelfTestLab,
    SelfTestSecrets,
    check_reddit_with_credentials,
    check_reddit_without_credentials,
    check_stack_exchange_portuguese,
    check_stack_exchange_recorded,
    check_wikipedia_japanese,
    guarded_check,
)
from m09_community_web.selftest.checks_web import (
    DDGS_DEFAULT_SENTENCE,
    DOCUMENT_SEARCH_SENTENCE,
    QUOTA_FALLBACK_SENTENCE,
    SECRET_LEAK_SENTENCE,
    WEB_SKIP_SENTENCE,
    check_no_secret_keys_in_recordings_or_logs,
    check_web_all_removed_skipped,
    check_web_default_ddgs,
    check_web_document_search,
    check_web_quota_fallback,
)

SELFTEST_CONTACT_EMAIL: str = "selftest@rag-forge.local"


def _selftest_secrets() -> SelfTestSecrets:
    return SelfTestSecrets(
        stack_exchange_key="m09-selftest-se-key-8472",
        reddit_client_id="m09-selftest-reddit-id-9134",
        reddit_client_secret="m09-selftest-reddit-secret-5621",
        tavily_api_key="tvly-selftest-key-3091",
        exa_api_key="exa-selftest-key-6248",
    )


def _configure_selftest_harvest(context: RuntimeContext) -> None:
    current = context.section("harvest", HarvestSettings)
    updated = current.model_copy(
        update={
            "contact_email": SELFTEST_CONTACT_EMAIL,
            "per_host_min_interval_seconds": 0.0,
        }
    )
    write_section(context, "harvest", updated)


def _execute_checks(lab: SelfTestLab) -> list[SelfTestCheck]:
    checks = [
        guarded_check(STACK_EXCHANGE_SENTENCE, partial(check_stack_exchange_recorded, lab)),
        guarded_check(PORTUGUESE_SO_SENTENCE, partial(check_stack_exchange_portuguese, lab)),
        guarded_check(REDDIT_OK_SENTENCE, partial(check_reddit_with_credentials, lab)),
        guarded_check(REDDIT_SKIP_SENTENCE, partial(check_reddit_without_credentials, lab)),
        guarded_check(WIKIPEDIA_JA_SENTENCE, partial(check_wikipedia_japanese, lab)),
        guarded_check(DDGS_DEFAULT_SENTENCE, partial(check_web_default_ddgs, lab)),
        guarded_check(QUOTA_FALLBACK_SENTENCE, partial(check_web_quota_fallback, lab)),
        guarded_check(DOCUMENT_SEARCH_SENTENCE, partial(check_web_document_search, lab)),
        guarded_check(WEB_SKIP_SENTENCE, partial(check_web_all_removed_skipped, lab)),
        guarded_check(
            SECRET_LEAK_SENTENCE, partial(check_no_secret_keys_in_recordings_or_logs, lab)
        ),
    ]
    for check in checks:
        lab.context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
    return checks


def run_m09_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _configure_selftest_harvest(context)
        lab = SelfTestLab(
            context=context,
            fixtures_dir=resolve_fixtures_dir(),
            work_dir=app_root / "m09_selftest_work",
            secrets=_selftest_secrets(),
        )
        checks = _execute_checks(lab)
        passed_count = sum(1 for item in checks if item.passed)
        context.logger.event(
            MODULE_ID,
            "INFO",
            "selftest_finished",
            {"passed": passed_count, "total": len(checks)},
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
