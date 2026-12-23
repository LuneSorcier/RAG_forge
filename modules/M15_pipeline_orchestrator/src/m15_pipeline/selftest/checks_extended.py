from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.api import FakeEmbeddingEngine
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import StagingOutcome
from m12_extended_access.contracts import ENDPOINT_WARNING
from m14_knowledge_store.api import delete_pack, open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.acquisition import AcquisitionJob, run_acquisition
from m15_pipeline.contracts import (
    BuildSettings,
    DoctorCommand,
    PipelineEvent,
    SourceFinished,
    WarningRaised,
)
from m15_pipeline.demo.content import DEMO_THEMES, DEMO_TITLE
from m15_pipeline.doctor import run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import close_extended, production_extended
from m15_pipeline.selftest.lab import ScriptedPrompt, SelfTestCheck, verdict
from m15_pipeline.selftest.portal import (
    PortalLab,
    open_portal_lab,
    portal_limits,
    portal_target,
)
from m15_pipeline.services import AcquisitionServices

UNREACHABLE_SLUG: str = "demo-m15-unreachable-check"
EXTENDED_SENTENCE: str = (
    "With extended access configured for the test portal, a source with no open link is "
    "downloaded through it"
)
UNREACHABLE_SENTENCE: str = (
    'An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml"'
    " and the build goes on with open sources"
)
BROWSER_SENTENCE: str = "The health check also lists the automation browser"


def _stage_one(
    lab: PortalLab, scenario: RuntimeContext, events: list[PipelineEvent]
) -> StagingOutcome:
    emitter = EventEmitter(scenario, events.append)
    port = production_extended(scenario, emitter, ScriptedPrompt(), "full_auto")
    try:
        guard_scope = open_staging_guard(lab.context, portal_limits(), lab.policy(), port)
        with guard_scope as guard, guard.acquire(portal_target()) as outcome:
            return outcome
    finally:
        close_extended(port)


def check_extended_download(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        events: list[PipelineEvent] = []
        outcome = _stage_one(lab, lab.scenario("portal", "/portal"), events)
        artifact = outcome.artifact
        channel = artifact.acquisition_channel if artifact is not None else "none"
        expected_url = lab.url("/files/paper.pdf")
        resolved = artifact.resolved_url if artifact is not None else "none"
    actual = f"status={outcome.status} channel={channel} url={resolved}"
    expected = f"status=staged channel=extended_access url={expected_url}"
    return verdict(EXTENDED_SENTENCE, expected, actual)


def _plan_item(rank: int, title: str, links: tuple[DownloadLink, ...]) -> PlannedSourceItem:
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId(f"doi:10.5555/rag-forge-m15-open-{rank}"),
        rank=rank,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title=title,
        authors=("M15 Lab",),
        publication_year=2026,
        doi=f"10.5555/rag-forge-m15-open-{rank}",
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=links,
        discovered_by_providers=("m15-lab",),
        language="en",
        language_from_record=True,
        cosine_score=0.9,
        llm_score=None,
        semantic_score=0.9,
        relevance_rationale="M15 self-test source",
    )


def _two_source_plan(lab: PortalLab) -> AcquisitionPlan:
    link = DownloadLink(url=lab.url("/files/open.pdf"), channel="open_link")
    return AcquisitionPlan(
        plan_version=1,
        topic_slug=UNREACHABLE_SLUG,
        canonical_title=DEMO_TITLE,
        core_themes=DEMO_THEMES,
        source_budget=2,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_only",
        items=(
            _plan_item(1, "Source without an open link", ()),
            _plan_item(2, "Source with an open link", (link,)),
        ),
    )


def _build_with_down_endpoint(
    lab: PortalLab, scenario: RuntimeContext, events: list[PipelineEvent]
) -> str:
    emitter = EventEmitter(scenario, events.append)
    extended = production_extended(scenario, emitter, ScriptedPrompt(), "full_auto")
    engine = FakeEmbeddingEngine()
    request = PackOpenRequest(
        topic_slug=UNREACHABLE_SLUG,
        canonical_title=DEMO_TITLE,
        brief_hash="m15-unreachable-check",
        execution_mode="full_auto",
    )
    services = AcquisitionServices(engine=engine, extended=extended, policy=lab.policy())
    try:
        with open_pack_writer(scenario, request, engine) as writer:
            job = AcquisitionJob(
                _two_source_plan(lab),
                writer,
                services,
                emitter,
                BuildSettings(),
                retry_deferred=False,
            )
            return run_acquisition(scenario, job).status
    finally:
        close_extended(extended)
        delete_pack(scenario, UNREACHABLE_SLUG)


def check_unreachable_endpoint(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        events: list[PipelineEvent] = []
        status = _build_with_down_endpoint(lab, lab.scenario("down", "/down"), events)
    warnings = tuple(event.message for event in events if isinstance(event, WarningRaised))
    outcomes = tuple(event.outcome for event in events if isinstance(event, SourceFinished))
    actual = f"warnings={'|'.join(warnings)} outcomes={','.join(outcomes)} status={status}"
    expected = (
        f"warnings={ENDPOINT_WARNING} outcomes=skipped_unavailable,committed status=completed"
    )
    return verdict(UNREACHABLE_SENTENCE, expected, actual)


def check_browser_listed(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        checks = run_doctor(lab.scenario("doctor", "/portal"), DoctorCommand()).checks
    browser = tuple(check for check in checks if check.name == "browser")
    marked = all(check.detail.startswith(("OK", "MISSING")) for check in browser)
    states = " ".join(f"{check.name}={'OK' if check.ok else 'MISSING'}" for check in browser)
    actual = f"count={len(checks)} browser_listed={len(browser) == 1} marked={marked}"
    check = verdict(BROWSER_SENTENCE, "count=8 browser_listed=True marked=True", actual)
    return check.model_copy(update={"actual": f"{actual} ({states})"})
