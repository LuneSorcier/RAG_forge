from collections.abc import Callable
from dataclasses import dataclass

from m02_runtime.api import RuntimeContext, redact_contact_email
from m02_runtime.contracts import Cancelled, ExecutionMode
from m04_embeddings.contracts import EmbeddingEngine, EmbeddingModelUnavailable
from m06_harvest_core.api import user_agent
from m10_acquisition_planner.api import apply_operator_selection, plan_from_json, plan_to_json
from m10_acquisition_planner.contracts import AcquisitionPlan
from m11_staging_guard.api import NoExtendedAccess
from m14_knowledge_store.api import open_pack_reader, open_pack_writer, pack_exists
from m14_knowledge_store.contracts import PackOpenRequest, PackStoreUnavailable
from m15_pipeline.acquisition import AcquisitionJob, run_acquisition
from m15_pipeline.contracts import (
    BuildSettings,
    BuildStatus,
    BuildSummary,
    ConfirmPlanCommand,
    OperatorPrompt,
    PackNotFoundError,
    ResumeCommand,
)
from m15_pipeline.demo.kit import is_demo_slug, open_demo_kit
from m15_pipeline.diagnostics import emit_ranking_warning
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import close_extended, production_extended
from m15_pipeline.handoff import operator_gate
from m15_pipeline.reading_list import CanonicalHints, catalog_plan
from m15_pipeline.services import AcquisitionServices, production_acquisition, production_engine
from m15_pipeline.summary import RunTally, build_summary, finish_run

NO_SAVED_PLAN_MESSAGE: str = "This pack has no saved plan to continue"

type PlanRebinder = Callable[[AcquisitionPlan], AcquisitionPlan]


@dataclass(frozen=True)
class PackJobRequest:
    topic_slug: str
    execution_mode: ExecutionMode | None
    excluded_numbers: tuple[int, ...] | None
    contact_email: str | None = None


@dataclass(frozen=True)
class StoredPack:
    canonical_title: str
    brief_hash: str
    embedding_model: str
    execution_mode: ExecutionMode


@dataclass(frozen=True)
class PackRun:
    request: PackJobRequest
    stored: StoredPack
    mode: ExecutionMode
    services: AcquisitionServices
    rebind: PlanRebinder


def _no_engine(model_id: str, dimensions: int) -> EmbeddingEngine | None:
    _ = (model_id, dimensions)
    return None


def _stored_pack(context: RuntimeContext, topic_slug: str) -> StoredPack:
    reader = open_pack_reader(context, topic_slug, _no_engine)
    summary = reader.summary()
    return StoredPack(
        canonical_title=summary.canonical_title,
        brief_hash=reader.get_manifest().brief_hash,
        embedding_model=summary.embedding_model,
        execution_mode=summary.execution_mode,
    )


def _ended(
    context: RuntimeContext, emitter: EventEmitter, topic_slug: str, message: str
) -> BuildSummary:
    status: BuildStatus = "failed"
    return finish_run(emitter, build_summary(context, topic_slug, status, RunTally(), message))


def _stopped(
    context: RuntimeContext, emitter: EventEmitter, topic_slug: str, error: Exception
) -> BuildSummary:
    if isinstance(error, Cancelled):
        return finish_run(emitter, build_summary(context, topic_slug, "cancelled", RunTally()))
    return _ended(context, emitter, topic_slug, str(error))


def _selected(plan: AcquisitionPlan, excluded_numbers: tuple[int, ...]) -> AcquisitionPlan:
    kept = tuple(item.canonical_id for item in plan.items if item.rank not in excluded_numbers)
    return apply_operator_selection(plan, kept)


def _run_pack(context: RuntimeContext, run: PackRun, emitter: EventEmitter) -> BuildSummary:
    request, stored = run.request, run.stored
    pack_request = PackOpenRequest(
        topic_slug=request.topic_slug,
        canonical_title=stored.canonical_title,
        brief_hash=stored.brief_hash,
        execution_mode=run.mode,
    )
    try:
        with open_pack_writer(context, pack_request, run.services.engine) as writer:
            plan_text = writer.load_plan_text()
            if plan_text is None:
                return _ended(context, emitter, request.topic_slug, NO_SAVED_PLAN_MESSAGE)
            plan = run.rebind(plan_from_json(plan_text))
            if request.excluded_numbers is not None:
                plan = _selected(plan, request.excluded_numbers)
                writer.save_plan_text(plan_to_json(plan))
            catalog_plan(context, writer, plan, CanonicalHints())
            emit_ranking_warning(context, emitter, plan.ranking_mode)
            settings = context.section("build", BuildSettings)
            retry_deferred = run.mode == "review_plan"
            retry_unavailable = not isinstance(run.services.extended, NoExtendedAccess)
            job = AcquisitionJob(
                plan,
                writer,
                run.services,
                emitter,
                settings,
                retry_deferred=retry_deferred,
                retry_unavailable=retry_unavailable,
                localized_topic_queries=plan.localized_topic_queries,
            )
            return run_acquisition(context, job)
    except PackStoreUnavailable as error:
        return _ended(context, emitter, request.topic_slug, str(error))


def _continue_pack(
    context: RuntimeContext, request: PackJobRequest, emitter: EventEmitter, prompt: OperatorPrompt
) -> BuildSummary:
    slug = request.topic_slug
    if not pack_exists(context, slug):
        return _ended(context, emitter, slug, str(PackNotFoundError(slug)))
    stored = _stored_pack(context, slug)
    mode = request.execution_mode or stored.execution_mode
    if is_demo_slug(slug):
        with open_demo_kit() as kit:
            gate = operator_gate(emitter, prompt)
            services = kit.acquisition(
                mode, gate, user_agent(context, contact_email=request.contact_email)
            )
            return _run_pack(context, PackRun(request, stored, mode, services, kit.rebind), emitter)
    try:
        engine = production_engine(context, stored.embedding_model)
        extended = production_extended(context, emitter, prompt, mode)
    except (EmbeddingModelUnavailable, Cancelled) as error:
        return _stopped(context, emitter, slug, error)
    try:
        services = production_acquisition(
            context, engine, extended, contact_email=request.contact_email
        )
        run = PackRun(request, stored, mode, services, lambda plan: plan)
        return _run_pack(context, run, emitter)
    finally:
        close_extended(extended)


def run_resume(
    context: RuntimeContext, command: ResumeCommand, emitter: EventEmitter, prompt: OperatorPrompt
) -> BuildSummary:
    contact_email = (
        None if command.contact_email is None else command.contact_email.get_secret_value()
    )
    if contact_email:
        redact_contact_email(context.logger, contact_email)
    request = PackJobRequest(command.topic_slug, command.execution_mode, None, contact_email)
    return _continue_pack(context, request, emitter, prompt)


def run_confirm(
    context: RuntimeContext,
    command: ConfirmPlanCommand,
    emitter: EventEmitter,
    prompt: OperatorPrompt,
) -> BuildSummary:
    request = PackJobRequest(command.topic_slug, None, command.excluded_numbers)
    return _continue_pack(context, request, emitter, prompt)
