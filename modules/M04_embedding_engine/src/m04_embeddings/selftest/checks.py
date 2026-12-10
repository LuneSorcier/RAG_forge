import subprocess
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled, ConfigInvalid
from m04_embeddings.contracts import (
    E5_DIMENSIONS,
    MODEL_UNAVAILABLE_MESSAGE,
    EmbeddingEngine,
    EmbeddingModelUnavailable,
)
from m04_embeddings.factory import build_engine
from m04_embeddings.fastembed_engine import FastEmbedEngine
from m04_embeddings.model_store import FASTEMBED_FOLDER
from m04_embeddings.vectors import cosine_similarity

STORAGE_SENTENCE: str = "The model is stored in the app's .runtime\\models folder"
DIMENSIONS_SENTENCE: str = "Each sentence becomes 384 numbers"
CAT_SENTENCE: str = (
    '"O gato dorme no sofá" is closer to "The cat sleeps on the couch" '
    'than to "Quarterly tax invoice"'
)
SPANISH_SENTENCE: str = '"búsqueda híbrida" is closer to "hybrid search" than to "chocolate cake"'
SCRIPTS_SENTENCE: str = (
    '"ハイブリッド検索" (Japanese), "гибридный поиск" (Russian) and "हाइब्रिड खोज" (Hindi) '
    'are each closer to "hybrid search" than to "chocolate cake"'
)
OFFLINE_SENTENCE: str = "Works with internet access blocked (offline mode)"
UNKNOWN_MODEL_SENTENCE: str = (
    'A model name that does not exist is refused with "embedding model not available"'
)
UNKNOWN_MODEL_ID: str = "rag-forge/model-that-does-not-exist"
RUNTIME_FOLDER_NAME: str = ".runtime"
MODELS_FOLDER_NAME: str = "models"
SAMPLE_SENTENCES: tuple[str, ...] = (
    "Hybrid search combines keywords and vectors.",
    "A busca híbrida combina palavras e vetores.",
    "ハイブリッド検索はキーワードとベクトルを組み合わせる。",
    "Гибридный поиск объединяет ключевые слова и векторы.",
)


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        ConfigInvalid,
        Cancelled,
        EmbeddingModelUnavailable,
    ) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def check_model_storage(context: RuntimeContext, engine: EmbeddingEngine) -> SelfTestCheck:
    models_dir = context.paths.models_dir
    folder = engine.model_folder if isinstance(engine, FastEmbedEngine) else None
    inside = folder is not None and folder.is_relative_to(models_dir / FASTEMBED_FOLDER)
    named_right = (
        models_dir.name == MODELS_FOLDER_NAME and models_dir.parent.name == RUNTIME_FOLDER_NAME
    )
    shown = folder.relative_to(models_dir.parent).as_posix() if inside and folder else str(folder)
    return SelfTestCheck(
        sentence=STORAGE_SENTENCE,
        passed=inside and named_right,
        expected=f"model folder under .../{RUNTIME_FOLDER_NAME}/{MODELS_FOLDER_NAME}/fastembed",
        actual=f"models_dir={models_dir.as_posix()}, model_folder={shown}",
    )


def check_dimensions(engine: EmbeddingEngine) -> SelfTestCheck:
    batch = engine.embed(SAMPLE_SENTENCES, "passage")
    lengths = sorted({len(vector) for vector in batch.vectors})
    passed = (
        len(batch.vectors) == len(SAMPLE_SENTENCES)
        and lengths == [E5_DIMENSIONS]
        and engine.dimensions == E5_DIMENSIONS
    )
    return SelfTestCheck(
        sentence=DIMENSIONS_SENTENCE,
        passed=passed,
        expected=f"{len(SAMPLE_SENTENCES)} vectors of {E5_DIMENSIONS} numbers",
        actual=f"{len(batch.vectors)} vectors of lengths {lengths}",
    )


def _closer_scores(
    engine: EmbeddingEngine, probe: str, related: str, unrelated: str
) -> tuple[float, float]:
    probe_vector = engine.embed([probe], "query").vectors[0]
    related_vector, unrelated_vector = engine.embed([related, unrelated], "passage").vectors
    return (
        cosine_similarity(probe_vector, related_vector),
        cosine_similarity(probe_vector, unrelated_vector),
    )


def check_closer(
    engine: EmbeddingEngine,
    sentence: str,
    probes: tuple[str, ...],
    pair: tuple[str, str],
) -> SelfTestCheck:
    related, unrelated = pair
    results = [(probe, *_closer_scores(engine, probe, related, unrelated)) for probe in probes]
    passed = all(near > far for _, near, far in results)
    actual = "; ".join(f"{probe}: {near:.4f} vs {far:.4f}" for probe, near, far in results)
    return SelfTestCheck(
        sentence=sentence,
        passed=passed,
        expected=f'cosine to "{related}" above cosine to "{unrelated}" for every probe',
        actual=actual,
    )


def _cache_entries(cache_dir: Path) -> list[str]:
    if not cache_dir.is_dir():
        return []
    return sorted(item.name for item in cache_dir.iterdir())


def check_unknown_model(context: RuntimeContext) -> SelfTestCheck:
    cache_dir = context.paths.models_dir / FASTEMBED_FOLDER
    entries_before = _cache_entries(cache_dir)
    message = "no error raised"
    try:
        build_engine(context, UNKNOWN_MODEL_ID)
    except EmbeddingModelUnavailable as error:
        message = str(error)
    entries_after = _cache_entries(cache_dir)
    passed = message.startswith(MODEL_UNAVAILABLE_MESSAGE) and entries_before == entries_after
    return SelfTestCheck(
        sentence=UNKNOWN_MODEL_SENTENCE,
        passed=passed,
        expected=f"{MODEL_UNAVAILABLE_MESSAGE}: {UNKNOWN_MODEL_ID} and nothing downloaded",
        actual=f"{message} (cache unchanged={entries_before == entries_after})",
    )
