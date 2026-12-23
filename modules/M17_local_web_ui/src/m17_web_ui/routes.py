import queue
from collections.abc import AsyncIterator
from typing import Annotated

import anyio.to_thread
from fastapi import APIRouter, Depends, Query, Request
from sse_starlette import EventSourceResponse, ServerSentEvent

from m02_runtime.api import redact_contact_email
from m15_pipeline.contracts import (
    BuildCommand,
    BuildDefaults,
    BuildDefaultsCommand,
    BuildSummary,
    ConfigureLlmCommand,
    GetReadingListCommand,
    ListPacksCommand,
    ListPacksResult,
    QueryCommand,
    QueryResult,
    ReadingListView,
    ResumeCommand,
    SetupResult,
)
from m17_web_ui.contracts import (
    WebBuildJobResponse,
    WebConfirmPlanPayload,
    WebHandoffAck,
    WebHandoffDecision,
    WebImportDetails,
    WebResumeBuildPayload,
    WebSearchPayload,
    WebSetupPayload,
    WebStartBuildPayload,
)
from m17_web_ui.jobs import BuildJob, StreamEnd
from m17_web_ui.security import post_guard, read_guard
from m17_web_ui.services import WebServices, planned_slug, run_info
from m17_web_ui.uploads import import_upload

STREAM_POLL_SECONDS: float = 0.25


def _next_item(job: BuildJob) -> StreamEnd | ServerSentEvent | None:
    try:
        item = job.stream.get(timeout=STREAM_POLL_SECONDS)
    except queue.Empty:
        return None if job.is_active() or not job.stream.empty() else StreamEnd(job.status)
    if isinstance(item, StreamEnd):
        return item
    return ServerSentEvent(data=item.model_dump_json(), event=item.kind)


async def _frames(job: BuildJob) -> AsyncIterator[ServerSentEvent]:
    while True:
        item = await anyio.to_thread.run_sync(_next_item, job)
        if item is None:
            continue
        if isinstance(item, StreamEnd):
            return
        yield item


def _read_routes(services: WebServices, router: APIRouter) -> None:
    guard = [Depends(read_guard(services.token))]

    @router.get("/packs", description="List the saved Knowledge Packs.", dependencies=guard)
    def list_packs() -> ListPacksResult:
        return run_info(services.context, ListPacksCommand(), ListPacksResult)

    @router.get(
        "/build-defaults",
        description="Search Languages, depth and mode to prefill the build form.",
        dependencies=guard,
    )
    def build_defaults() -> BuildDefaults:
        return run_info(services.context, BuildDefaultsCommand(), BuildDefaults)

    @router.get(
        "/builds/{job_id}/events",
        description="Server-sent stream of pipeline events for one build job.",
        dependencies=guard,
    )
    async def build_events(job_id: str) -> EventSourceResponse:
        return EventSourceResponse(_frames(services.registry.get(job_id)))


def _start_build_command(services: WebServices, payload: WebStartBuildPayload) -> BuildCommand:
    if payload.contact_email is not None:
        redact_contact_email(services.context.logger, payload.contact_email.get_secret_value())
    return BuildCommand(
        prompt=payload.prompt,
        depth_profile=payload.depth_profile,
        execution_mode=payload.execution_mode,
        search_languages=payload.search_languages,
        demo=payload.demo,
        contact_email=payload.contact_email,
    )


def _resume_build_command(
    services: WebServices, topic_slug: str, payload: WebResumeBuildPayload
) -> ResumeCommand:
    if payload.contact_email is not None:
        redact_contact_email(services.context.logger, payload.contact_email.get_secret_value())
    return ResumeCommand(
        topic_slug=topic_slug,
        execution_mode=payload.execution_mode,
        contact_email=payload.contact_email,
    )


def _build_routes(services: WebServices, router: APIRouter) -> None:
    guard = [Depends(post_guard(services.token))]
    registry = services.registry

    @router.post("/builds", description="Start a build.", dependencies=guard)
    def start_build(payload: WebStartBuildPayload) -> WebBuildJobResponse:
        command = _start_build_command(services, payload)
        return registry.start(command, planned_slug(command)).response()

    @router.post(
        "/builds/{topic_slug}/resume",
        description="Continue a saved pack.",
        dependencies=guard,
    )
    def resume_build(topic_slug: str, payload: WebResumeBuildPayload) -> WebBuildJobResponse:
        command = _resume_build_command(services, topic_slug, payload)
        return registry.start(command, topic_slug).response()

    @router.post(
        "/builds/{job_id}/confirm",
        description="Download the sources left ticked in the Review-Plan.",
        dependencies=guard,
    )
    def confirm_plan(job_id: str, payload: WebConfirmPlanPayload) -> WebBuildJobResponse:
        return registry.confirm(job_id, payload.excluded_numbers).response()

    @router.post(
        "/builds/{job_id}/cancel", description="Cancel a running build.", dependencies=guard
    )
    def cancel_build(job_id: str) -> WebBuildJobResponse:
        return registry.cancel(job_id).response()


def _operator_routes(services: WebServices, router: APIRouter) -> None:
    guard = [Depends(post_guard(services.token))]

    @router.post(
        "/handoffs/{handoff_id}",
        description="Tell a waiting Visible Browser Handoff that the operator is done or skips.",
        dependencies=guard,
    )
    def answer_handoff(handoff_id: str, decision: WebHandoffDecision) -> WebHandoffAck:
        services.broker.deliver(handoff_id, decision.action)
        return WebHandoffAck(handoff_id=handoff_id, action=decision.action)

    @router.post(
        "/setup",
        description="Save the AI service settings; the key is stored and never returned.",
        dependencies=guard,
    )
    def save_setup(payload: WebSetupPayload) -> SetupResult:
        command = ConfigureLlmCommand.model_validate(
            {
                "preset": payload.preset,
                "base_url": payload.base_url,
                "model": payload.model,
                "api_key": payload.api_key,
            }
        )
        return run_info(services.context, command, SetupResult)

    @router.post("/search", description="Search a saved pack.", dependencies=guard)
    def search_pack(payload: WebSearchPayload) -> QueryResult:
        command = QueryCommand(
            topic_slug=payload.topic_slug, query_text=payload.query_text, top_k=payload.top_k
        )
        return run_info(services.context, command, QueryResult)


def _reading_list_routes(services: WebServices, router: APIRouter) -> None:
    @router.get(
        "/packs/{topic_slug}/reading-list",
        description="Canonical works of a saved pack and where to find them.",
        dependencies=[Depends(read_guard(services.token))],
        response_model_exclude={"summary", "sources"},
    )
    def reading_list(topic_slug: str) -> ReadingListView:
        command = GetReadingListCommand(topic_slug=topic_slug)
        return run_info(services.context, command, ReadingListView)

    @router.post(
        "/packs/{topic_slug}/import",
        description="Attach a local PDF, EPUB, Markdown or text file sent as the request body.",
        dependencies=[Depends(post_guard(services.token))],
    )
    async def import_local_file(
        topic_slug: str, details: Annotated[WebImportDetails, Query()], request: Request
    ) -> BuildSummary:
        return await import_upload(services, topic_slug, details, request)


def build_router(services: WebServices) -> APIRouter:
    router = APIRouter(prefix="/api")
    _read_routes(services, router)
    _build_routes(services, router)
    _operator_routes(services, router)
    _reading_list_routes(services, router)
    return router
