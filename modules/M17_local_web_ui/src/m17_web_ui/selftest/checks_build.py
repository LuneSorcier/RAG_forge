from m15_pipeline.contracts import HandoffRequested, PipelineEvent, ReviewReady
from m17_web_ui.contracts import BUSY_MESSAGE, WebBuildJobResponse
from m17_web_ui.selftest.lab import JsonBody, SelfTestCheck, WebLab, verdict

DEMO_SENTENCE: str = (
    'A demo build started from the web page showed progress for 6 sources and ended "completed"'
)
REVIEW_SENTENCE: str = (
    "Review-Plan: the plan was shown, 2 sources were unticked, and only 4 were downloaded"
)
CANCEL_SENTENCE: str = 'The Cancel button stopped a running demo build, which ended "cancelled"'
BUSY_SENTENCE: str = (
    'A second build started while one is running is refused with "A build is already running"'
)
HANDOFF_SENTENCE: str = (
    "In the sign-in demo, the web page showed the operator prompt, and clicking Done "
    "continued the build"
)
DEMO_PACK_PROMPT: str = "Offline Hybrid RAG"
SIGN_IN_TITLE: str = "Hybrid Search Behind a Sign-in Portal"


def demo_body(prompt: str, *, demo: str = "standard", mode: str = "full_auto") -> JsonBody:
    return {"prompt": prompt, "demo": demo, "execution_mode": mode, "depth_profile": "quick"}


def check_demo_build(lab: WebLab) -> SelfTestCheck:
    record = lab.follow(lab.start(demo_body(DEMO_PACK_PROMPT)))
    started = len(set(record.started_numbers()))
    raw_ok = record.peak_raw_files() <= 1
    actual = f"started={started} status={record.final_status} raw_ok={raw_ok}"
    return verdict(DEMO_SENTENCE, "started=6 status=completed raw_ok=True", actual)


def check_review_plan(lab: WebLab) -> SelfTestCheck:
    paused_job = lab.start(demo_body("Offline Hybrid RAG Review", mode="review_plan"))
    paused = lab.follow(paused_job)
    plans = [event.plan for event in paused.events if isinstance(event, ReviewReady)]
    confirmed_reply = lab.post(
        f"/api/builds/{paused_job.job_id}/confirm", {"excluded_numbers": [2, 5]}
    )
    confirmed_reply.raise_for_status()
    confirmed = lab.follow(lab.job_from(confirmed_reply))
    numbers = confirmed.started_numbers()
    actual = (
        f"plan={len(plans[-1].items) if plans else 0} paused={paused.final_status} "
        f"paused_started={len(paused.started_numbers())} downloaded={len(numbers)} "
        f"excluded={2 not in numbers and 5 not in numbers} status={confirmed.final_status}"
    )
    expected = (
        "plan=6 paused=paused_for_review paused_started=0 downloaded=4 "
        "excluded=True status=completed"
    )
    return verdict(REVIEW_SENTENCE, expected, actual)


def _confirmed_sign_in_job(lab: WebLab, prompt: str) -> WebBuildJobResponse:
    paused_job = lab.start(demo_body(prompt, demo="handoff", mode="review_plan"))
    lab.follow(paused_job)
    reply = lab.post(f"/api/builds/{paused_job.job_id}/confirm")
    reply.raise_for_status()
    return lab.job_from(reply)


def check_cancel(lab: WebLab) -> SelfTestCheck:
    job = _confirmed_sign_in_job(lab, "Offline Hybrid RAG Cancel")
    replies: list[int] = []

    def cancel_now(event: PipelineEvent) -> None:
        if isinstance(event, HandoffRequested):
            replies.append(lab.post(f"/api/builds/{job.job_id}/cancel").status_code)

    record = lab.follow(job, cancel_now)
    actual = f"cancel_http={replies} status={record.final_status}"
    return verdict(CANCEL_SENTENCE, "cancel_http=[200] status=cancelled", actual)


def check_busy(lab: WebLab) -> SelfTestCheck:
    job = _confirmed_sign_in_job(lab, "Offline Hybrid RAG Busy")
    refusals: list[str] = []

    def try_second(event: PipelineEvent) -> None:
        if isinstance(event, HandoffRequested):
            second = lab.post("/api/builds", demo_body("Offline Hybrid RAG Busy Two"))
            refusals.append(f"{second.status_code}/{second.json().get('detail')}")
            lab.post(f"/api/builds/{job.job_id}/cancel")

    record = lab.follow(job, try_second)
    actual = f"second={refusals} first={record.final_status}"
    expected = f"second=['409/{BUSY_MESSAGE}'] first=cancelled"
    return verdict(BUSY_SENTENCE, expected, actual)


def check_handoff_done(lab: WebLab) -> SelfTestCheck:
    job = _confirmed_sign_in_job(lab, "Offline Hybrid RAG Handoff")
    shown: list[str] = []
    replies: list[int] = []

    def click_done(event: PipelineEvent) -> None:
        if isinstance(event, HandoffRequested):
            shown.append(event.notice.title)
            replies.append(lab.answer_handoff(event, "done"))

    record = lab.follow(job, click_done)
    finished = record.finished()
    committed = finished.summary.sources_committed if finished is not None else -1
    actual = f"shown={shown} done_http={replies} committed={committed} status={record.final_status}"
    expected = f"shown=['{SIGN_IN_TITLE}'] done_http=[200] committed=2 status=completed"
    return verdict(HANDOFF_SENTENCE, expected, actual)
