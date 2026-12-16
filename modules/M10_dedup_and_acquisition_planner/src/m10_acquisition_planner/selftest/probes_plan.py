from m02_runtime.api import RuntimeContext
from m10_acquisition_planner.identifiers import is_pdf_link, is_redirector_link
from m10_acquisition_planner.planner import (
    apply_operator_selection,
    plan_from_json,
    plan_to_json,
)
from m10_acquisition_planner.selftest.checks import SelfTestCheck, outcome, run_main_plan
from m10_acquisition_planner.selftest.dataset import DOI_ONLY_DOI, LOCATOR_PDF_URL, MERGED_DOI
from m10_acquisition_planner.selftest.recordings import main_recordings

DEDUP_SENTENCE: str = "30 recorded results with 6 duplicates became 24 unique sources"
MERGED_LINKS_SENTENCE: str = "A merged source keeps all 3 download links, open PDF link first"
QUICK_PLAN_SENTENCE: str = "Quick plan: 15 primary and 7 reserve sources"
UNTICK_SENTENCE: str = (
    "Source number 2, once unticked, stays unticked after saving and reopening the plan"
)
LOCATOR_SENTENCE: str = (
    "The open-access lookup (test version) added an open PDF link to 1 source that had only a DOI"
)


def check_deduplication(context: RuntimeContext) -> SelfTestCheck:
    recorded_count = len(main_recordings())
    plan = run_main_plan(context).plan
    unique = recorded_count - plan.deduplicated_removed_count
    actual = (
        f"{recorded_count} recorded, {plan.deduplicated_removed_count} removed, {unique} unique"
    )
    passed = (recorded_count, plan.deduplicated_removed_count, unique) == (30, 6, 24)
    return outcome(
        DEDUP_SENTENCE, passed=passed, expected="30 recorded, 6 removed, 24 unique", actual=actual
    )


def check_merged_links(context: RuntimeContext) -> SelfTestCheck:
    plan = run_main_plan(context).plan
    merged = next(item for item in plan.items if item.doi == MERGED_DOI)
    urls = tuple(link.url for link in merged.download_links)
    open_urls = tuple(link.url for link in merged.download_links if link.channel == "open_link")
    passed = len(open_urls) == 3 and is_pdf_link(urls[0])
    return outcome(
        MERGED_LINKS_SENTENCE,
        passed=passed,
        expected="3 links, the first an open PDF",
        actual=repr(urls),
    )


def check_quick_plan(context: RuntimeContext) -> SelfTestCheck:
    plan = run_main_plan(context).plan
    primary = sum(1 for item in plan.items if item.role == "primary")
    reserve = sum(1 for item in plan.items if item.role == "reserve")
    actual = f"{primary} primary and {reserve} reserve"
    return outcome(
        QUICK_PLAN_SENTENCE,
        passed=(primary, reserve) == (15, 7),
        expected="15 primary and 7 reserve",
        actual=actual,
    )


def check_untick_survives_reopen(context: RuntimeContext) -> SelfTestCheck:
    plan = run_main_plan(context).plan
    second = plan.items[1]
    kept = tuple(item.canonical_id for item in plan.items if item.rank != second.rank)
    reopened = plan_from_json(plan_to_json(apply_operator_selection(plan, kept)))
    flags = tuple(item.included for item in reopened.items)
    passed = flags[1] is False and all(flags[:1] + flags[2:]) and reopened.items[1].rank == 2
    return outcome(
        UNTICK_SENTENCE,
        passed=passed,
        expected="source 2 unticked, all others ticked",
        actual=repr(flags),
    )


def check_open_access_lookup(context: RuntimeContext) -> SelfTestCheck:
    run = run_main_plan(context)
    located = [
        item
        for item in run.plan.items
        if any(
            link.channel == "open_access_locator" and not is_redirector_link(link.url)
            for link in item.download_links
        )
    ]
    urls = tuple(
        link.url
        for item in located
        for link in item.download_links
        if not is_redirector_link(link.url)
    )
    passed = (
        len(located) == 1
        and located[0].doi == DOI_ONLY_DOI
        and urls == (LOCATOR_PDF_URL,)
        and run.locator.looked_up == (DOI_ONLY_DOI,)
    )
    actual = f"lookups {run.locator.looked_up!r}, added links {urls!r}"
    return outcome(
        LOCATOR_SENTENCE,
        passed=passed,
        expected=f"1 lookup adding {LOCATOR_PDF_URL}",
        actual=actual,
    )
