from m15_pipeline.contracts import (
    ConfirmPlanCommand,
    HandoffDeferred,
    HandoffRequested,
    SourceFinished,
)
from m15_pipeline.selftest.checks_demo import DEMO_PROMPT, demo_build
from m15_pipeline.selftest.lab import PipelineLab, ScriptedPrompt, SelfTestCheck, verdict

DEFERRED_SENTENCE: str = (
    "In the sign-in demo, Full-Auto defers the source that needs the operator and lists it "
    "at the end"
)
OPERATOR_SENTENCE: str = (
    'In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" '
    "the source is saved"
)
GATED_TITLE: str = "Hybrid Search Behind a Sign-in Portal"


def check_deferred_handoff(lab: PipelineLab) -> SelfTestCheck:
    prompt = ScriptedPrompt()
    record = lab.run(demo_build(f"{DEMO_PROMPT} sign-in", demo="handoff"), prompt=prompt)
    summary = record.summary
    events = record.events
    last_finished = max(
        (index for index, event in enumerate(events) if isinstance(event, SourceFinished)),
        default=-1,
    )
    listed = tuple(
        event.title for event in events[last_finished + 1 :] if isinstance(event, HandoffDeferred)
    )
    actual = (
        f"status={summary.status} saved={summary.sources_committed} "
        f"deferred={summary.sources_deferred_human} listed_at_end={','.join(listed)} "
        f"operator_asked={len(prompt.notices)}"
    )
    expected = f"status=completed saved=1 deferred=1 listed_at_end={GATED_TITLE} operator_asked=0"
    return verdict(DEFERRED_SENTENCE, expected, actual)


def check_operator_handoff(lab: PipelineLab) -> SelfTestCheck:
    paused = lab.run(demo_build(f"{DEMO_PROMPT} sign-in review", "review_plan", "handoff"))
    prompt = ScriptedPrompt("done")
    confirmed = lab.run(ConfirmPlanCommand(topic_slug=paused.summary.topic_slug), prompt=prompt)
    shown = tuple(
        event.notice.title for event in confirmed.events if isinstance(event, HandoffRequested)
    )
    gated_outcome = next(
        (event.outcome for event in confirmed.finished() if event.title == GATED_TITLE), "none"
    )
    summary = confirmed.summary
    actual = (
        f"paused={paused.summary.status} prompt_shown={','.join(shown)} "
        f"asked={len(prompt.notices)} gated={gated_outcome} saved={summary.sources_committed}"
    )
    expected = (
        f"paused=paused_for_review prompt_shown={GATED_TITLE} asked=1 gated=committed saved=2"
    )
    return verdict(OPERATOR_SENTENCE, expected, actual)
