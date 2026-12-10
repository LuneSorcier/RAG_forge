from pathlib import Path

from fastembed import TextEmbedding
from tokenizers import Tokenizer

from m02_runtime.api import RuntimeContext
from m04_embeddings.contracts import (
    EmbeddingEngine,
    EmbeddingModelUnavailable,
    EmbeddingsSettings,
)
from m04_embeddings.fastembed_engine import MODULE_ID, FastEmbedEngine, LoadedModel
from m04_embeddings.model_store import (
    TOKENIZER_FILE,
    ModelDescription,
    describe_model,
    fastembed_cache_dir,
    locate_model_folder,
)


def _settings(context: RuntimeContext) -> EmbeddingsSettings:
    return context.section("embeddings", EmbeddingsSettings)


def _require_description(context: RuntimeContext, model_id: str) -> ModelDescription:
    description = describe_model(model_id)
    if description is None:
        context.logger.event(MODULE_ID, "ERROR", "model_unknown", {"model_id": model_id})
        raise EmbeddingModelUnavailable(model_id)
    return description


def _refuse(context: RuntimeContext, model_id: str, reason: str) -> EmbeddingModelUnavailable:
    context.logger.event(
        MODULE_ID, "ERROR", "model_unavailable", {"model_id": model_id, "reason": reason}
    )
    return EmbeddingModelUnavailable(model_id)


def _load_local(description: ModelDescription, cache_dir: Path, folder: Path) -> LoadedModel:
    text_embedding = TextEmbedding(
        model_name=description.model_id,
        cache_dir=str(cache_dir),
        local_files_only=True,
    )
    return LoadedModel(
        model_id=description.model_id,
        dimensions=description.dimensions,
        folder=folder,
        text_embedding=text_embedding,
        tokenizer=Tokenizer.from_file(str(folder / TOKENIZER_FILE)),
    )


def build_engine(context: RuntimeContext, model_id: str | None = None) -> EmbeddingEngine:
    settings = _settings(context)
    wanted = (model_id if model_id is not None else settings.model_id).strip()
    description = _require_description(context, wanted)
    cache_dir = fastembed_cache_dir(context.paths)
    folder = locate_model_folder(cache_dir, description)
    if folder is None:
        raise _refuse(context, wanted, "not_on_disk")
    try:
        loaded = _load_local(description, cache_dir, folder)
    except (ValueError, OSError, RuntimeError) as error:
        raise _refuse(context, wanted, type(error).__name__) from None
    context.logger.event(
        MODULE_ID,
        "INFO",
        "engine_built",
        {"model_id": loaded.model_id, "dimensions": loaded.dimensions},
    )
    return FastEmbedEngine(loaded, settings.cosine_floor, context)


def fetch_model(context: RuntimeContext, model_id: str | None = None) -> None:
    wanted = (model_id if model_id is not None else _settings(context).model_id).strip()
    description = _require_description(context, wanted)
    cache_dir = fastembed_cache_dir(context.paths)
    cache_dir.mkdir(parents=True, exist_ok=True)
    context.logger.event(MODULE_ID, "INFO", "fetch_started", {"model_id": wanted})
    try:
        TextEmbedding(model_name=description.model_id, cache_dir=str(cache_dir))
    except (ValueError, OSError, RuntimeError) as error:
        raise _refuse(context, wanted, type(error).__name__) from None
    folder = locate_model_folder(cache_dir, description)
    if folder is None:
        raise _refuse(context, wanted, "missing_after_download")
    context.logger.event(
        MODULE_ID, "INFO", "fetch_finished", {"model_id": wanted, "folder": folder.as_posix()}
    )
