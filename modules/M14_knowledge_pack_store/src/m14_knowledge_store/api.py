from collections.abc import Callable
from contextlib import AbstractContextManager

from m02_runtime.api import RuntimeContext
from m04_embeddings.contracts import EmbeddingEngine
from m14_knowledge_store.cli import run_cli
from m14_knowledge_store.connection import probe_capabilities
from m14_knowledge_store.contracts import (
    PackOpenRequest,
    PackReader,
    PackSummary,
    PackWriter,
    SqliteCapabilities,
)
from m14_knowledge_store.packs import (
    engine_factory_for,
    pack_dir_for,
    pack_is_present,
    remove_pack,
    summarize_packs,
)
from m14_knowledge_store.reader import open_reader
from m14_knowledge_store.sample import build_sample_pack
from m14_knowledge_store.writer import writer_session

__all__ = (
    "check_sqlite_capabilities",
    "default_engine_factory",
    "delete_pack",
    "list_packs",
    "main",
    "open_pack_reader",
    "open_pack_writer",
    "pack_exists",
    "write_sample_pack",
)


def pack_exists(context: RuntimeContext, topic_slug: str) -> bool:
    return pack_is_present(context, topic_slug)


def open_pack_writer(
    context: RuntimeContext, request: PackOpenRequest, engine: EmbeddingEngine
) -> AbstractContextManager[PackWriter]:
    return writer_session(context, request, engine)


def delete_pack(context: RuntimeContext, topic_slug: str) -> None:
    remove_pack(context, topic_slug)


def open_pack_reader(
    context: RuntimeContext,
    topic_slug: str,
    engine_factory: Callable[[str, int], EmbeddingEngine | None],
) -> PackReader:
    return open_reader(context, pack_dir_for(context, topic_slug), engine_factory)


def default_engine_factory(
    context: RuntimeContext,
) -> Callable[[str, int], EmbeddingEngine | None]:
    return engine_factory_for(context)


def list_packs(context: RuntimeContext) -> tuple[PackSummary, ...]:
    return summarize_packs(context)


def check_sqlite_capabilities() -> SqliteCapabilities:
    return probe_capabilities()


def write_sample_pack(context: RuntimeContext, topic_slug: str) -> PackSummary:
    return build_sample_pack(context, topic_slug)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
