import json
from functools import partial
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings
from m07_scholarly.fixtures_spec import resolve_fixtures_dir
from m07_scholarly.providers_openalex import MODULE_ID
from m07_scholarly.selftest.checks import (
    CORE_SKIP_SENTENCE,
    OPENALEX_JA_SENTENCE,
    PROVIDER_CHECKS,
    UNPAYWALL_SENTENCE,
    SelfTestCheck,
    SelfTestLab,
    check_core_skipped_others_ok,
    check_openalex_japanese,
    check_recorded_provider,
    check_unpaywall_plos_one,
    guarded_check,
)

TEST_KEY_SECRET: str = "RAG_FORGE_LLM_API_KEY"
FALLBACK_TEST_KEY: str = "m07-selftest-placeholder-key"
SELFTEST_CONTACT_EMAIL: str = "selftest@rag-forge.local"


def _resolve_test_key(context: RuntimeContext) -> str:
    secret = context.secret(TEST_KEY_SECRET)
    return FALLBACK_TEST_KEY if secret is None else secret.get_secret_value()


def _configure_selftest_harvest(context: RuntimeContext) -> None:
    current = context.section("harvest", HarvestSettings)
    updated = current.model_copy(update={"contact_email": SELFTEST_CONTACT_EMAIL})
    write_section(context, "harvest", updated)


def _execute_checks(lab: SelfTestLab) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    for provider_name, sentence in PROVIDER_CHECKS:
        checks.append(
            guarded_check(sentence, partial(check_recorded_provider, lab, provider_name, sentence))
        )
    checks.append(guarded_check(UNPAYWALL_SENTENCE, partial(check_unpaywall_plos_one, lab)))
    checks.append(guarded_check(CORE_SKIP_SENTENCE, partial(check_core_skipped_others_ok, lab)))
    checks.append(guarded_check(OPENALEX_JA_SENTENCE, partial(check_openalex_japanese, lab)))
    for check in checks:
        lab.context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
    return checks


def run_m07_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _configure_selftest_harvest(context)
        lab = SelfTestLab(
            context=context,
            fixtures_dir=resolve_fixtures_dir(),
            work_dir=app_root / "m07_selftest_work",
            test_key=_resolve_test_key(context),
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
