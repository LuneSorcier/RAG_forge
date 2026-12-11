import re
import shutil
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext
from m04_embeddings.api import build_engine
from m04_embeddings.contracts import EmbeddingEngine, EmbeddingModelUnavailable
from m14_knowledge_store.contracts import (
    MODULE_ID,
    PackDeleteRefused,
    PackStoreUnavailable,
    PackSummary,
)
from m14_knowledge_store.errors import invalid_slug
from m14_knowledge_store.reader import read_session, summary_from
from m14_knowledge_store.writer import DATABASE_FILE

SLUG_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9-]{1,80}$")
DEMO_PREFIX: str = "demo-"


def pack_dir_for(context: RuntimeContext, topic_slug: str) -> Path:
    if SLUG_PATTERN.fullmatch(topic_slug) is None:
        raise invalid_slug(topic_slug)
    return context.paths.knowledge_bases_dir / topic_slug


def pack_is_present(context: RuntimeContext, topic_slug: str) -> bool:
    if SLUG_PATTERN.fullmatch(topic_slug) is None:
        return False
    return (pack_dir_for(context, topic_slug) / DATABASE_FILE).is_file()


def remove_pack(context: RuntimeContext, topic_slug: str) -> None:
    if not topic_slug.startswith(DEMO_PREFIX) or SLUG_PATTERN.fullmatch(topic_slug) is None:
        context.logger.event(
            MODULE_ID, "WARNING", "pack_delete_refused", {"topic_slug": topic_slug}
        )
        raise PackDeleteRefused(topic_slug)
    pack_dir = pack_dir_for(context, topic_slug)
    if pack_dir.exists():
        shutil.rmtree(pack_dir)
    context.logger.event(MODULE_ID, "INFO", "pack_deleted", {"topic_slug": topic_slug})


def summarize_packs(context: RuntimeContext) -> tuple[PackSummary, ...]:
    root = context.paths.knowledge_bases_dir
    if not root.is_dir():
        return ()
    summaries: list[PackSummary] = []
    for folder in sorted(root.iterdir()):
        database_file = folder / DATABASE_FILE
        if not database_file.is_file():
            continue
        try:
            with read_session(database_file) as (connection, _):
                summaries.append(summary_from(connection))
        except PackStoreUnavailable:
            context.logger.event(
                MODULE_ID, "WARNING", "pack_unreadable", {"topic_slug": folder.name}
            )
    return tuple(summaries)


def engine_factory_for(context: RuntimeContext) -> Callable[[str, int], EmbeddingEngine | None]:
    def factory(model_id: str, dimensions: int) -> EmbeddingEngine | None:
        try:
            engine = build_engine(context, model_id)
        except EmbeddingModelUnavailable:
            return None
        return engine if engine.dimensions == dimensions else None

    return factory
