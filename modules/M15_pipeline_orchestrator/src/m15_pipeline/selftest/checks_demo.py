from m02_runtime.api import RuntimeContext, slugify
from m14_knowledge_store.api import write_sample_pack
from m15_pipeline.contracts import (
    PACK_EXISTS_MESSAGE,
    BuildCommand,
    ConfirmPlanCommand,
    InspectCommand,
    InspectResult,
    PipelineEvent,
    ResumeCommand,
    ReviewReady,
    SourceFinished,
    SourceStarted,
)
from m15_pipeline.selftest.lab import PipelineLab, RunRecord, SelfTestCheck, verdict

FULL_AUTO_SENTENCE: str = (
    "Full-Auto demo build finished: 5 saved, 1 rejected (web login page), status completed"
)
RESERVE_SENTENCE: str = "The reserve source replaced the rejected one"
REVIEW_SENTENCE: str = (
    "Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded "
    "(3 saved, 1 rejected)"
)
RESUME_SENTENCE: str = (
    "The build was stopped after 2 sources were saved; the resumed build skipped those 2, "
    "processed the remaining 4 (3 saved, 1 rejected), and saved no source twice"
)
CANCEL_SENTENCE: str = (
    "Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw "
    "file left"
)
EXISTS_SENTENCE: str = (
    'Building a pack that already exists is refused with "This pack already exists. '
    'Use resume to continue it."'
)
DEMO_PROMPT: str = "Offline Hybrid RAG"
LOGIN_REASON: str = "REJECTED_HTML_ERROR_PAGE"


def demo_build(prompt: str, mode: str = "full_auto", demo: str = "standard") -> BuildCommand:
    return BuildCommand.model_validate(
        {"prompt": prompt, "depth_profile": "quick", "execution_mode": mode, "demo": demo}
    )


def _counts(record: RunRecord) -> str:
    summary = record.summary
    return (
        f"status={summary.status} saved={summary.sources_committed} "
        f"rejected={summary.sources_rejected} downloaded={len(record.started())}"
    )


def check_full_auto(record: RunRecord) -> SelfTestCheck:
    rejected = tuple(event for event in record.finished() if event.outcome == "rejected")
    reasons = ",".join(f"{event.number}:{event.reason_code}" for event in rejected)
    actual = f"{_counts(record)} rejected_reasons={reasons}"
    expected = f"status=completed saved=5 rejected=1 downloaded=6 rejected_reasons=4:{LOGIN_REASON}"
    return verdict(FULL_AUTO_SENTENCE, expected, actual)


def check_reserve(record: RunRecord) -> SelfTestCheck:
    order = tuple(f"{event.number}:{event.outcome}" for event in record.finished())
    reserve_saved = "6:committed" in order and order.index("4:rejected") < order.index(
        "6:committed"
    )
    actual = f"reserve_saved_after_rejection={reserve_saved} order={','.join(order)}"
    expected = (
        "reserve_saved_after_rejection=True order=1:committed,2:committed,3:committed,"
        "4:rejected,5:committed,6:committed"
    )
    return verdict(RESERVE_SENTENCE, expected, actual)


def check_review_plan(lab: PipelineLab) -> SelfTestCheck:
    paused = lab.run(demo_build(f"{DEMO_PROMPT} review", "review_plan"))
    shown = sum(len(event.plan.items) for event in paused.events if isinstance(event, ReviewReady))
    slug = paused.summary.topic_slug
    confirmed = lab.run(ConfirmPlanCommand(topic_slug=slug, excluded_numbers=(2, 5)))
    actual = f"paused={paused.summary.status} shown={shown} {_counts(confirmed)}"
    expected = "paused=paused_for_review shown=6 status=completed saved=3 rejected=1 downloaded=4"
    return verdict(REVIEW_SENTENCE, expected, actual)


def _cancel_after_two_saved(event: PipelineEvent, job: RuntimeContext) -> None:
    if isinstance(event, SourceFinished) and event.outcome == "committed" and event.number == 2:
        job.cancel.cancel()


def check_resume(lab: PipelineLab) -> SelfTestCheck:
    stopped = lab.run(demo_build(f"{DEMO_PROMPT} resume"), hook=_cancel_after_two_saved)
    slug = stopped.summary.topic_slug
    resumed = lab.run(ResumeCommand(topic_slug=slug))
    numbers = stopped.committed_numbers() + resumed.committed_numbers()
    inspected = lab.run(InspectCommand(topic_slug=slug)).result
    pack_saved = (
        sum(1 for source in inspected.sources if source.outcome == "committed")
        if isinstance(inspected, InspectResult)
        else -1
    )
    actual = (
        f"first={stopped.summary.status}/{stopped.summary.sources_committed} "
        f"skipped={resumed.summary.sources_skipped_already_committed} {_counts(resumed)} "
        f"unique_saves={len(set(numbers)) == len(numbers)} pack_saved={pack_saved}"
    )
    expected = (
        "first=cancelled/2 skipped=2 status=completed saved=3 rejected=1 downloaded=4 "
        "unique_saves=True pack_saved=5"
    )
    return verdict(RESUME_SENTENCE, expected, actual)


def _cancel_on_third_source(event: PipelineEvent, job: RuntimeContext) -> None:
    if isinstance(event, SourceStarted) and event.number == 3:
        job.cancel.cancel()


def check_cancel(lab: PipelineLab) -> SelfTestCheck:
    record = lab.run(demo_build(f"{DEMO_PROMPT} cancel"), hook=_cancel_on_third_source)
    summary = record.summary
    actual = (
        f"status={summary.status} saved={summary.sources_committed} "
        f"raw_files={lab.staging_file_count()}"
    )
    return verdict(CANCEL_SENTENCE, "status=cancelled saved=2 raw_files=0", actual)


def check_existing_pack(lab: PipelineLab) -> SelfTestCheck:
    prompt = "Existing Sample Pack"
    write_sample_pack(lab.context, slugify(prompt))
    record = lab.run(BuildCommand(prompt=prompt))
    actual = f"status={record.summary.status} message={record.summary.failure_message}"
    return verdict(EXISTS_SENTENCE, f"status=failed message={PACK_EXISTS_MESSAGE}", actual)
