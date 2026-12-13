import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, ConfigInvalid, RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingModelUnavailable
from m11_staging_guard.contracts import BuildFolderBusy, StagingDeleteFailed
from m14_knowledge_store.contracts import PackStoreUnavailable
from m15_pipeline.contracts import MODULE_ID, PackNotFoundError
from m15_pipeline.selftest.checks_demo import (
    CANCEL_SENTENCE,
    DEMO_PROMPT,
    EXISTS_SENTENCE,
    FULL_AUTO_SENTENCE,
    RESERVE_SENTENCE,
    RESUME_SENTENCE,
    REVIEW_SENTENCE,
    check_cancel,
    check_existing_pack,
    check_full_auto,
    check_reserve,
    check_resume,
    check_review_plan,
    demo_build,
)
from m15_pipeline.selftest.checks_extended import (
    BROWSER_SENTENCE,
    EXTENDED_SENTENCE,
    UNREACHABLE_SENTENCE,
    check_browser_listed,
    check_extended_download,
    check_unreachable_endpoint,
)
from m15_pipeline.selftest.checks_handoff import (
    DEFERRED_SENTENCE,
    OPERATOR_SENTENCE,
    check_deferred_handoff,
    check_operator_handoff,
)
from m15_pipeline.selftest.checks_misc import (
    DOCTOR_SENTENCE,
    LOG_STEPS_SENTENCE,
    SEARCH_SENTENCE,
    check_doctor,
    check_log_steps,
    check_search,
)
from m15_pipeline.selftest.checks_topic import (
    COOKING_SENTENCE,
    JAPANESE_SENTENCE,
    check_cooking_and_rag,
    check_japanese_paper,
)
from m15_pipeline.selftest.lab import PipelineLab, RunRecord, SelfTestCheck

REDACTION_PROBE_KEY: str = "RAG_FORGE_LLM_API_KEY"

type PlannedCheck = tuple[str, Callable[[], SelfTestCheck]]


class FullAutoRun:
    def __init__(self, lab: PipelineLab) -> None:
        self._lab = lab
        self._record: RunRecord | None = None

    def record(self) -> RunRecord:
        if self._record is None:
            self._record = self._lab.run(demo_build(DEMO_PROMPT))
        return self._record

    @property
    def topic_slug(self) -> str:
        return self.record().summary.topic_slug


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        ConfigInvalid,
        Cancelled,
        EmbeddingModelUnavailable,
        PackStoreUnavailable,
        PackNotFoundError,
        BuildFolderBusy,
        StagingDeleteFailed,
        subprocess.SubprocessError,
    ) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def _planned_checks(context: RuntimeContext) -> list[PlannedCheck]:
    lab = PipelineLab(context)
    full_auto = FullAutoRun(lab)
    return [
        (FULL_AUTO_SENTENCE, lambda: check_full_auto(full_auto.record())),
        (RESERVE_SENTENCE, lambda: check_reserve(full_auto.record())),
        (REVIEW_SENTENCE, lambda: check_review_plan(lab)),
        (RESUME_SENTENCE, lambda: check_resume(lab)),
        (CANCEL_SENTENCE, lambda: check_cancel(lab)),
        (COOKING_SENTENCE, lambda: check_cooking_and_rag(context)),
        (JAPANESE_SENTENCE, lambda: check_japanese_paper(context)),
        (EXISTS_SENTENCE, lambda: check_existing_pack(lab)),
        (DEFERRED_SENTENCE, lambda: check_deferred_handoff(lab)),
        (OPERATOR_SENTENCE, lambda: check_operator_handoff(lab)),
        (LOG_STEPS_SENTENCE, lambda: check_log_steps(lab)),
        (SEARCH_SENTENCE, lambda: check_search(lab, full_auto.topic_slug)),
        (DOCTOR_SENTENCE, lambda: check_doctor(lab)),
        (EXTENDED_SENTENCE, lambda: check_extended_download(context)),
        (UNREACHABLE_SENTENCE, lambda: check_unreachable_endpoint(context)),
        (BROWSER_SENTENCE, lambda: check_browser_listed(context)),
    ]


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(context):
        check = guarded_check(sentence, probe)
        context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def _log_redaction_probe(context: RuntimeContext) -> None:
    key = context.secret(REDACTION_PROBE_KEY)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "redaction_probe",
        {"name": REDACTION_PROBE_KEY, "value": key.get_secret_value() if key else None},
    )


def run_m15_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _log_redaction_probe(context)
        checks = _run_checks(context)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
