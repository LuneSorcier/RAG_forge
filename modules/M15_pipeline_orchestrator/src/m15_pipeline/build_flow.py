from dataclasses import dataclass
from types import MappingProxyType

from m02_runtime.api import RuntimeContext, redact_contact_email, slugify
from m02_runtime.contracts import Cancelled, DepthProfileName, ExecutionMode, LanguageCode
from m04_embeddings.contracts import EmbeddingModelUnavailable
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import (
    BriefSettings,
    EmptyPrompt,
    ResearchPromptInput,
    SemanticResearchBrief,
)
from m06_harvest_core.api import run_harvest, user_agent
from m06_harvest_core.contracts import HarvestSettings
from m10_acquisition_planner.api import build_plan, plan_to_json
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m14_knowledge_store.api import delete_pack, open_pack_writer, pack_exists
from m14_knowledge_store.contracts import PackOpenRequest, PackStoreUnavailable
from m15_pipeline.acquisition import AcquisitionJob, run_acquisition
from m15_pipeline.contracts import (
    PACK_EXISTS_MESSAGE,
    BuildCommand,
    BuildSettings,
    BuildStatus,
    BuildSummary,
    OperatorPrompt,
)
from m15_pipeline.conversions import harvest_query, review_view
from m15_pipeline.demo.kit import DEMO_SLUG_PREFIX, DemoVariant, demo_budgets, open_demo_kit
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import production_extended
from m15_pipeline.handoff import operator_gate
from m15_pipeline.services import (
    AcquisitionServices,
    PlanningServices,
    production_acquisition,
    production_engine,
    production_planning,
)
from m15_pipeline.summary import RunTally, build_summary, finish_run
from m15_pipeline.topic_check import localized_topic_queries, topic_query_text

NO_PLAN_MESSAGE: str = "Planning, harvest and ranking found no sources for this topic"
DEMO_LANGUAGES: tuple[LanguageCode, ...] = ("en",)
FALLBACK_LANGUAGE_WARNING: str = (
    "LLM was unavailable during planning; non-prompt search languages were skipped "
    "and only the prompt language was searched."
)


@dataclass(frozen=True)
class BuildRequest:
    topic_slug: str
    prompt: str
    depth_profile: DepthProfileName
    execution_mode: ExecutionMode
    search_languages: tuple[LanguageCode, ...] | None
    demo_variant: DemoVariant | None
    settings: BuildSettings
    contact_email: str | None = None


@dataclass(frozen=True)
class BuildJob:
    request: BuildRequest
    planning: PlanningServices
    acquisition: AcquisitionServices
    emitter: EventEmitter


def _ended(
    context: RuntimeContext,
    emitter: EventEmitter,
    topic_slug: str,
    status: BuildStatus,
    message: str | None = None,
) -> BuildSummary:
    return finish_run(emitter, build_summary(context, topic_slug, status, RunTally(), message))


def _shaped_brief(brief: SemanticResearchBrief, request: BuildRequest) -> SemanticResearchBrief:
    if request.demo_variant is None:
        return brief.model_copy(update={"topic_slug": request.topic_slug})
    source_budget, reserve_budget = demo_budgets(request.demo_variant)
    return brief.model_copy(
        update={
            "topic_slug": request.topic_slug,
            "source_budget": source_budget,
            "reserve_budget": reserve_budget,
        }
    )


def _requested_language_count(context: RuntimeContext, request: BuildRequest) -> int:
    if request.search_languages is not None:
        return len(dict.fromkeys(request.search_languages))
    brief_settings = context.section("brief", BriefSettings)
    limit = brief_settings.languages_per_profile[request.depth_profile]
    return min(limit, len(dict.fromkeys(brief_settings.search_languages)))


def _warn_if_fallback_skipped_languages(
    context: RuntimeContext,
    request: BuildRequest,
    brief: SemanticResearchBrief,
    emitter: EventEmitter,
) -> None:
    if (
        brief.planning_mode == "deterministic_fallback"
        and _requested_language_count(context, request) > 1
    ):
        emitter.warning(FALLBACK_LANGUAGE_WARNING)


def _localized_queries(brief: SemanticResearchBrief) -> MappingProxyType[LanguageCode, str]:
    if brief.planning_mode == "deterministic_fallback":
        return MappingProxyType({})
    return localized_topic_queries(brief.query_sets)


def _topic_settings(
    brief: SemanticResearchBrief,
    plan: AcquisitionPlan,
    settings: BuildSettings,
) -> tuple[str, float]:
    if brief.planning_mode == "deterministic_fallback":
        return brief.canonical_title, settings.fallback_min_topic_similarity
    return topic_query_text(plan.canonical_title, plan.core_themes), settings.min_topic_similarity


def _make_plan(
    context: RuntimeContext, job: BuildJob
) -> tuple[SemanticResearchBrief, AcquisitionPlan]:
    request, planning, emitter = job.request, job.planning, job.emitter
    emitter.stage("plan")
    prompt_input = ResearchPromptInput(
        prompt_text=request.prompt,
        depth_profile=request.depth_profile,
        search_languages=request.search_languages,
    )
    brief = _shaped_brief(plan_brief(context, prompt_input, planning.llm), request)
    _warn_if_fallback_skipped_languages(context, request, brief, emitter)
    emitter.stage("harvest")
    harvest = context.section("harvest", HarvestSettings)
    query = harvest_query(brief, harvest.max_candidates_per_provider_language)
    batch = run_harvest(context, query, planning.providers, planning.http)
    emitter.stage("rank")
    adapters = PlannerAdapters(
        llm=planning.llm, engine=planning.engine, locator=planning.locator, http=planning.http
    )
    plan_request = AcquisitionPlanRequest(brief=brief, harvest_batch=batch)
    return brief, build_plan(context, plan_request, adapters)


def _store_and_run(
    context: RuntimeContext, job: BuildJob, brief: SemanticResearchBrief, plan: AcquisitionPlan
) -> BuildSummary:
    request, emitter = job.request, job.emitter
    pack_request = PackOpenRequest(
        topic_slug=request.topic_slug,
        canonical_title=brief.canonical_title,
        brief_hash=brief.brief_hash,
        execution_mode=request.execution_mode,
    )
    try:
        with open_pack_writer(context, pack_request, job.acquisition.engine) as writer:
            writer.save_plan_text(plan_to_json(plan))
            if request.execution_mode == "review_plan":
                context.cancel.raise_if_cancelled()
                emitter.stage("review")
                emitter.review_ready(review_view(plan))
                tally = RunTally(planned=len(plan.items))
                paused = build_summary(context, request.topic_slug, "paused_for_review", tally)
                return finish_run(emitter, paused)
            topic_query, min_similarity = _topic_settings(brief, plan, request.settings)
            acquisition_job = AcquisitionJob(
                plan,
                writer,
                job.acquisition,
                emitter,
                request.settings,
                retry_deferred=False,
                topic_query=topic_query,
                min_topic_similarity=min_similarity,
                localized_topic_queries=_localized_queries(brief),
            )
            return run_acquisition(context, acquisition_job)
    except Cancelled:
        return _ended(context, emitter, request.topic_slug, "cancelled")
    except PackStoreUnavailable as error:
        return _ended(context, emitter, request.topic_slug, "failed", str(error))


def _plan_and_acquire(context: RuntimeContext, job: BuildJob) -> BuildSummary:
    slug, emitter = job.request.topic_slug, job.emitter
    try:
        brief, plan = _make_plan(context, job)
    except Cancelled:
        return _ended(context, emitter, slug, "cancelled")
    except EmptyPrompt as error:
        return _ended(context, emitter, slug, "failed", error.message)
    if not plan.items:
        return _ended(context, emitter, slug, "failed", NO_PLAN_MESSAGE)
    return _store_and_run(context, job, brief, plan)


def _production_build(
    context: RuntimeContext,
    request: BuildRequest,
    emitter: EventEmitter,
    prompt: OperatorPrompt,
) -> BuildSummary:
    if pack_exists(context, request.topic_slug):
        return _ended(context, emitter, request.topic_slug, "failed", PACK_EXISTS_MESSAGE)
    try:
        engine = production_engine(context)
    except EmbeddingModelUnavailable as error:
        return _ended(context, emitter, request.topic_slug, "failed", str(error))
    try:
        extended = production_extended(context, emitter, prompt, request.execution_mode)
    except Cancelled:
        return _ended(context, emitter, request.topic_slug, "cancelled")
    job = BuildJob(
        request=request,
        planning=production_planning(context, engine, contact_email=request.contact_email),
        acquisition=production_acquisition(
            context, engine, extended, contact_email=request.contact_email
        ),
        emitter=emitter,
    )
    return _plan_and_acquire(context, job)


def _demo_build(
    context: RuntimeContext,
    request: BuildRequest,
    variant: DemoVariant,
    emitter: EventEmitter,
    prompt: OperatorPrompt,
) -> BuildSummary:
    ranking = context.section("ranking", RankingSettings)
    if pack_exists(context, request.topic_slug):
        delete_pack(context, request.topic_slug)
    with open_demo_kit() as kit:
        gate = operator_gate(emitter, prompt)
        job = BuildJob(
            request=request,
            planning=kit.planning(variant, ranking.llm_batch_size),
            acquisition=kit.acquisition(
                request.execution_mode,
                gate,
                user_agent(context, contact_email=request.contact_email),
            ),
            emitter=emitter,
        )
        return _plan_and_acquire(context, job)


def run_build(
    context: RuntimeContext, command: BuildCommand, emitter: EventEmitter, prompt: OperatorPrompt
) -> BuildSummary:
    if not command.prompt.strip():
        return _ended(context, emitter, "", "failed", EmptyPrompt().message)
    settings = context.section("build", BuildSettings)
    variant: DemoVariant | None = None if command.demo == "none" else command.demo
    demo = variant is not None
    slug = slugify(command.prompt.strip())
    contact_email = (
        None if command.contact_email is None else command.contact_email.get_secret_value()
    )
    if contact_email:
        redact_contact_email(context.logger, contact_email)
    request = BuildRequest(
        topic_slug=f"{DEMO_SLUG_PREFIX}{slug}" if demo else slug,
        prompt=command.prompt,
        depth_profile=command.depth_profile or settings.default_depth_profile,
        execution_mode=command.execution_mode or settings.default_execution_mode,
        search_languages=DEMO_LANGUAGES if demo else command.search_languages,
        demo_variant=variant,
        settings=settings,
        contact_email=contact_email,
    )
    if variant is None:
        return _production_build(context, request, emitter, prompt)
    return _demo_build(context, request, variant, emitter, prompt)
