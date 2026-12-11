import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import override

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled, ConfigInvalid
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingEngine
from m14_knowledge_store.contracts import (
    HybridQueryRequest,
    HybridQueryResponse,
    HybridSearchHit,
    PackReader,
    PackStoreUnavailable,
)
from m14_knowledge_store.packs import pack_dir_for
from m14_knowledge_store.reader import open_reader

SAMPLE_SLUG: str = "m14-sample-pack"


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    app_root: Path
    work_dir: Path


class NarrowEngine(FakeEmbeddingEngine):
    @property
    @override
    def dimensions(self) -> int:
        return 8


def fake_factory(model_id: str, dimensions: int) -> EmbeddingEngine | None:
    engine = FakeEmbeddingEngine()
    if model_id != engine.model_id or dimensions != engine.dimensions:
        return None
    return engine


def narrow_factory(model_id: str, dimensions: int) -> EmbeddingEngine | None:
    _ = (model_id, dimensions)
    return NarrowEngine()


def make_check(sentence: str, expected: str, actual: str, *, passed: bool) -> SelfTestCheck:
    return SelfTestCheck(sentence=sentence, passed=passed, expected=expected, actual=actual)


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        sqlite3.Error,
        PackStoreUnavailable,
        ConfigInvalid,
        Cancelled,
    ) as error:
        return make_check(sentence, "no error", f"{type(error).__name__}: {error}", passed=False)


def sample_reader(
    context: RuntimeContext,
    topic_slug: str = SAMPLE_SLUG,
    factory: Callable[[str, int], EmbeddingEngine | None] = fake_factory,
) -> PackReader:
    return open_reader(context, pack_dir_for(context, topic_slug), factory)


def search(reader: PackReader, query_text: str) -> HybridQueryResponse:
    return reader.search(HybridQueryRequest(query_text=query_text))


def first_hit(response: HybridQueryResponse) -> HybridSearchHit | None:
    return response.hits[0] if response.hits else None


def describe_hit(hit: HybridSearchHit | None) -> str:
    if hit is None:
        return "no result"
    return f"{hit.source_title} / {hit.chunk_id} / page {hit.page_start}"
