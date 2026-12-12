import json

from m15_pipeline.contracts import MODULE_ID, DoctorCommand, DoctorReport, QueryCommand, QueryResult
from m15_pipeline.selftest.lab import PipelineLab, SelfTestCheck, verdict

LOG_STEPS_SENTENCE: str = (
    "The run log contains events from every step: plan, harvest, rank, download, extract, store"
)
SEARCH_SENTENCE: str = (
    'Searching the demo pack for "hybrid search" returns at least 1 result with title and page'
)
DOCTOR_SENTENCE: str = "The health check lists 7 requirements, each marked OK or MISSING"
REQUIRED_STEPS: tuple[str, ...] = ("plan", "harvest", "rank", "download", "extract", "store")
DOCTOR_NAMES: frozenset[str] = frozenset(
    {
        "python_runtime",
        "sqlite_fulltext",
        "sqlite_vector",
        "embedding_model",
        "ocr_models",
        "ai_service",
        "staging_empty",
    }
)


def _logged_stages(lab: PipelineLab) -> frozenset[str]:
    stages: set[str] = set()
    log_text = lab.context.logger.log_file.read_text(encoding="utf-8")
    for line in log_text.splitlines():
        record = json.loads(line)
        if record.get("module_id") == MODULE_ID and record.get("event") == "stage_changed":
            stages.add(str(record.get("payload", {}).get("stage")))
    return frozenset(stages)


def check_log_steps(lab: PipelineLab) -> SelfTestCheck:
    stages = _logged_stages(lab)
    found = tuple(step for step in REQUIRED_STEPS if step in stages)
    return verdict(LOG_STEPS_SENTENCE, ",".join(REQUIRED_STEPS), ",".join(found))


def check_search(lab: PipelineLab, topic_slug: str) -> SelfTestCheck:
    result = lab.run(QueryCommand(topic_slug=topic_slug, query_text="hybrid search")).result
    hits = result.hits if isinstance(result, QueryResult) else ()
    complete = tuple(hit for hit in hits if hit.title and hit.page_start is not None)
    first = f" first={complete[0].title!r} page={complete[0].page_start}" if complete else ""
    actual = f"hits_with_title_and_page>=1={len(complete) >= 1}"
    check = verdict(SEARCH_SENTENCE, "hits_with_title_and_page>=1=True", actual)
    return check.model_copy(update={"actual": actual + first})


def check_doctor(lab: PipelineLab) -> SelfTestCheck:
    result = lab.run(DoctorCommand()).result
    checks = result.checks if isinstance(result, DoctorReport) else ()
    names = frozenset(check.name for check in checks)
    marked = all(check.detail.startswith(("OK", "MISSING")) for check in checks)
    actual = f"count={len(checks)} names_complete={names == DOCTOR_NAMES} marked={marked}"
    states = " ".join(f"{check.name}={'OK' if check.ok else 'MISSING'}" for check in checks)
    check = verdict(DOCTOR_SENTENCE, "count=7 names_complete=True marked=True", actual)
    return check.model_copy(update={"actual": f"{actual} ({states})"})
