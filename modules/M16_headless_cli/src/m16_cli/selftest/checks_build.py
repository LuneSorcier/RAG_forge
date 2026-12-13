import re

from m16_cli.selftest.lab import CliLab, SelfTestCheck, verdict

DEMO_STANDARD_SENTENCE: str = (
    '"build --demo standard" printed one line per source and ended with "status: completed"'
)
REVIEW_CONFIRM_SENTENCE: str = (
    '"build --demo standard --mode review_plan" printed 6 numbered sources and stopped; '
    '"confirm --uncheck 2,5" downloaded only 4'
)
QUERY_SENTENCE: str = (
    "A search of the demo pack for 'hybrid search' printed numbered results with title and page"
)
HANDOFF_SENTENCE: str = (
    "In the sign-in demo, the terminal asked for the operator, and pressing Enter continued "
    "the build"
)
SOURCE_STARTED_PATTERN: re.Pattern[str] = re.compile(r"^source (\d+)/\d+:")
SOURCE_FINISHED_PATTERN: re.Pattern[str] = re.compile(r"^source (\d+):")
NUMBERED_ITEM_PATTERN: re.Pattern[str] = re.compile(r"^([1-6])\.\s+\[(?:primary|reserve)\]")
QUERY_HIT_PATTERN: re.Pattern[str] = re.compile(r"^\d+\.\s+.+\(page \d+,")


def check_demo_standard(lab: CliLab) -> SelfTestCheck:
    out = lab.run(["build", "--demo", "standard"])
    finished_numbers = {
        int(match.group(1))
        for line in out.lines
        if (match := SOURCE_FINISHED_PATTERN.match(line)) is not None
    }
    last = out.lines[-1] if out.lines else ""
    actual = f"exit={out.exit_code} sources={len(finished_numbers)} last={last}"
    return verdict(DEMO_STANDARD_SENTENCE, "exit=0 sources=6 last=status: completed", actual)


def check_review_plan_and_confirm(lab: CliLab) -> SelfTestCheck:
    paused = lab.run(
        [
            "build",
            "--demo",
            "standard",
            "--mode",
            "review_plan",
            "--prompt",
            "Offline Hybrid RAG Review",
        ]
    )
    numbered = {
        int(match.group(1))
        for line in paused.lines
        if (match := NUMBERED_ITEM_PATTERN.match(line)) is not None
    }
    paused_started = sum(1 for line in paused.lines if SOURCE_STARTED_PATTERN.match(line))
    confirmed = lab.run(["confirm", "demo-offline-hybrid-rag-review", "--uncheck", "2,5"])
    downloaded = [
        int(match.group(1))
        for line in confirmed.lines
        if (match := SOURCE_STARTED_PATTERN.match(line)) is not None
    ]
    unchecked_excluded = 2 not in downloaded and 5 not in downloaded
    paused_last = paused.lines[-1] if paused.lines else ""
    confirmed_last = confirmed.lines[-1] if confirmed.lines else ""
    actual = (
        f"paused={paused.exit_code}/{paused_last} numbered={len(numbered)} "
        f"paused_started={paused_started} confirmed={confirmed.exit_code}/{confirmed_last} "
        f"downloaded={len(downloaded)} excluded={unchecked_excluded}"
    )
    expected = (
        "paused=0/status: paused_for_review numbered=6 paused_started=0 "
        "confirmed=0/status: completed downloaded=4 excluded=True"
    )
    return verdict(REVIEW_CONFIRM_SENTENCE, expected, actual)


def check_query_hybrid_search(lab: CliLab) -> SelfTestCheck:
    out = lab.run(["query", "demo-offline-hybrid-rag", "hybrid search"])
    hits = sum(1 for line in out.lines if QUERY_HIT_PATTERN.match(line) is not None)
    last = out.lines[-1] if out.lines else ""
    actual = f"exit={out.exit_code} has_hit={hits >= 1} last={last}"
    return verdict(QUERY_SENTENCE, "exit=0 has_hit=True last=status: completed", actual)


def check_handoff_terminal_enter(lab: CliLab) -> SelfTestCheck:
    paused = lab.run(
        [
            "build",
            "--demo",
            "handoff",
            "--mode",
            "review_plan",
            "--prompt",
            "Offline Hybrid RAG Handoff",
        ]
    )
    confirmed = lab.run(["confirm", "demo-offline-hybrid-rag-handoff"], stdin_text="\n")
    asked = "OPERATOR ACTION REQUIRED: Hybrid Search Behind a Sign-in Portal" in confirmed.text
    committed = "2. sources_committed: 2" in confirmed.lines
    last = confirmed.lines[-1] if confirmed.lines else ""
    actual = (
        f"paused={paused.exit_code} confirmed={confirmed.exit_code} "
        f"asked={asked} committed={committed} last={last}"
    )
    return verdict(
        HANDOFF_SENTENCE,
        "paused=0 confirmed=0 asked=True committed=True last=status: completed",
        actual,
    )
