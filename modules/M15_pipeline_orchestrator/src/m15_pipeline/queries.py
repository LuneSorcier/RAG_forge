from collections.abc import Callable

from m02_runtime.api import RuntimeContext
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingEngine
from m05_query_planner.contracts import BriefSettings
from m14_knowledge_store.api import (
    default_engine_factory,
    list_packs,
    open_pack_reader,
    pack_exists,
)
from m14_knowledge_store.contracts import HybridQueryRequest, PackReader
from m15_pipeline.contracts import (
    MODULE_ID,
    BuildDefaults,
    BuildSettings,
    GetReadingListCommand,
    InspectCommand,
    InspectResult,
    ListPacksResult,
    PackNotFoundError,
    QueryCommand,
    QueryResult,
    ReadingListView,
)
from m15_pipeline.conversions import pack_view, query_result, source_view

type EngineFactory = Callable[[str, int], EmbeddingEngine | None]


def _engine_factory(context: RuntimeContext) -> EngineFactory:
    fallback = default_engine_factory(context)
    demo_engine = FakeEmbeddingEngine()

    def factory(model_id: str, dimensions: int) -> EmbeddingEngine | None:
        if model_id == demo_engine.model_id and dimensions == demo_engine.dimensions:
            return demo_engine
        return fallback(model_id, dimensions)

    return factory


def _reader(context: RuntimeContext, topic_slug: str) -> PackReader:
    if not pack_exists(context, topic_slug):
        context.logger.event(MODULE_ID, "WARNING", "pack_not_found", {"topic_slug": topic_slug})
        raise PackNotFoundError(topic_slug)
    return open_pack_reader(context, topic_slug, _engine_factory(context))


def run_query(context: RuntimeContext, command: QueryCommand) -> QueryResult:
    reader = _reader(context, command.topic_slug)
    response = reader.search(HybridQueryRequest(query_text=command.query_text, top_k=command.top_k))
    context.logger.event(
        MODULE_ID,
        "INFO",
        "query_answered",
        {
            "topic_slug": command.topic_slug,
            "retrieval_mode": response.retrieval_mode,
            "hits": len(response.hits),
        },
    )
    return query_result(response)


def run_inspect(context: RuntimeContext, command: InspectCommand) -> InspectResult:
    reader = _reader(context, command.topic_slug)
    sources = tuple(source_view(source) for source in reader.list_sources())
    context.logger.event(MODULE_ID, "INFO", "pack_inspected", {"topic_slug": command.topic_slug})
    return InspectResult(summary=pack_view(reader.summary()), sources=sources)


def run_reading_list(context: RuntimeContext, command: GetReadingListCommand) -> ReadingListView:
    reader = _reader(context, command.topic_slug)
    listed = reader.reading_list()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "reading_list_read",
        {"topic_slug": command.topic_slug, "entries": len(listed.entries)},
    )
    return ReadingListView(
        topic_slug=listed.topic_slug,
        entries=listed.entries,
        summary=pack_view(reader.summary()),
        sources=tuple(source_view(source) for source in reader.list_sources()),
    )


def run_list_packs(context: RuntimeContext) -> ListPacksResult:
    packs = tuple(pack_view(summary) for summary in list_packs(context))
    context.logger.event(MODULE_ID, "INFO", "packs_listed", {"count": len(packs)})
    return ListPacksResult(packs=packs)


def run_build_defaults(context: RuntimeContext) -> BuildDefaults:
    brief = context.section("brief", BriefSettings)
    build = context.section("build", BuildSettings)
    allowed = frozenset(brief.search_languages)
    selected = tuple(
        code for code in dict.fromkeys(build.default_selected_languages) if code in allowed
    )
    return BuildDefaults(
        search_languages=brief.search_languages,
        default_selected_languages=selected,
        depth_profile=build.default_depth_profile,
        execution_mode=build.default_execution_mode,
    )
