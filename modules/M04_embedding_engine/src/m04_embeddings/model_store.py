from dataclasses import dataclass
from pathlib import Path

from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

from m02_runtime.contracts import PortablePaths
from m04_embeddings.contracts import DEFAULT_MODEL_ID, E5_DIMENSIONS

FASTEMBED_FOLDER: str = "fastembed"
E5_MODEL_FILE: str = "onnx/model.onnx"
TOKENIZER_FILE: str = "tokenizer.json"
HF_REPO_PREFIX: str = "models--"
HF_REPO_SEPARATOR: str = "--"
HF_MAIN_REF: str = "refs/main"
HF_SNAPSHOTS: str = "snapshots"


@dataclass(frozen=True)
class ModelDescription:
    model_id: str
    dimensions: int
    hf_repo: str
    model_file: str


def fastembed_cache_dir(paths: PortablePaths) -> Path:
    return paths.models_dir / FASTEMBED_FOLDER


def _is_listed(model_id: str) -> bool:
    wanted = model_id.lower()
    return any(
        str(entry.get("model", "")).lower() == wanted
        for entry in TextEmbedding.list_supported_models()
    )


def ensure_default_model_registered() -> None:
    if _is_listed(DEFAULT_MODEL_ID):
        return
    TextEmbedding.add_custom_model(
        model=DEFAULT_MODEL_ID,
        pooling=PoolingType.MEAN,
        normalization=True,
        sources=ModelSource(hf=DEFAULT_MODEL_ID),
        dim=E5_DIMENSIONS,
        model_file=E5_MODEL_FILE,
    )


def _hf_repo_of(sources: object) -> str:
    if isinstance(sources, dict):
        hf_repo = sources.get("hf")
        if isinstance(hf_repo, str):
            return hf_repo
    return ""


def describe_model(model_id: str) -> ModelDescription | None:
    ensure_default_model_registered()
    wanted = model_id.strip().lower()
    for entry in TextEmbedding.list_supported_models():
        if str(entry.get("model", "")).lower() != wanted:
            continue
        hf_repo = _hf_repo_of(entry.get("sources"))
        if not hf_repo:
            return None
        return ModelDescription(
            model_id=str(entry["model"]),
            dimensions=int(entry["dim"]),
            hf_repo=hf_repo,
            model_file=str(entry.get("model_file", E5_MODEL_FILE)),
        )
    return None


def _snapshot_candidates(repo_dir: Path) -> list[Path]:
    snapshots_dir = repo_dir / HF_SNAPSHOTS
    candidates: list[Path] = []
    main_ref = repo_dir / HF_MAIN_REF
    if main_ref.is_file():
        candidates.append(snapshots_dir / main_ref.read_text(encoding="utf-8").strip())
    if snapshots_dir.is_dir():
        candidates.extend(sorted(item for item in snapshots_dir.iterdir() if item.is_dir()))
    return candidates


def locate_model_folder(cache_dir: Path, description: ModelDescription) -> Path | None:
    repo_folder = HF_REPO_PREFIX + description.hf_repo.replace("/", HF_REPO_SEPARATOR)
    for candidate in _snapshot_candidates(cache_dir / repo_folder):
        has_model = (candidate / description.model_file).is_file()
        if has_model and (candidate / TOKENIZER_FILE).is_file():
            return candidate
    return None
