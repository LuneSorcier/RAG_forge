from dataclasses import fields
from pathlib import Path
from typing import Self

from m02_runtime.contracts import ConfigInvalid, PortablePaths

CONFIG_FOLDER: str = "config"
RUNTIME_FOLDER: str = ".runtime"
LOCKS_FOLDER: str = "locks"
MODELS_FOLDER: str = "models"
BROWSERS_FOLDER: str = "ms-playwright"
STAGING_FOLDER: str = ".staging"
KNOWLEDGE_BASES_FOLDER: str = "knowledge-bases"
APP_RUNTIME_LOGS_FOLDER: str = "app-runtime-logs"


class AppFolderMissingError(NotADirectoryError):
    @classmethod
    def for_root(cls, repo_root: Path) -> Self:
        return cls(f"The app folder does not exist: {repo_root}")


def build_portable_paths(repo_root: Path, cache_root: Path | None) -> PortablePaths:
    root = repo_root.resolve()
    config_dir = root / CONFIG_FOLDER
    runtime_dir = root / RUNTIME_FOLDER
    cache_dir = cache_root.resolve() if cache_root is not None else runtime_dir
    return PortablePaths(
        repo_root=root,
        config_dir=config_dir,
        runtime_config_file=config_dir / "runtime_config.yaml",
        secrets_file=config_dir / "secrets.env",
        extended_sources_config_file=config_dir / "extended_sources_config.yaml",
        extended_sources_mirrors_file=config_dir / "extended_sources_mirrors.txt",
        selectors_manifest_file=config_dir / "selectors.yaml",
        selectors_local_file=config_dir / "selectors.local.yaml",
        runtime_dir=runtime_dir,
        locks_dir=runtime_dir / LOCKS_FOLDER,
        models_dir=cache_dir / MODELS_FOLDER,
        browsers_dir=cache_dir / BROWSERS_FOLDER,
        staging_dir=root / STAGING_FOLDER,
        knowledge_bases_dir=root / KNOWLEDGE_BASES_FOLDER,
        app_runtime_logs_dir=root / APP_RUNTIME_LOGS_FOLDER,
    )


def runtime_path_items(paths: PortablePaths) -> tuple[tuple[str, Path], ...]:
    return tuple(
        (field_info.name, getattr(paths, field_info.name))
        for field_info in fields(paths)
        if field_info.name != "repo_root"
    )


def resolve_config_path(paths: PortablePaths, path: Path) -> Path:
    candidate = path if path.is_absolute() else paths.repo_root / path
    resolved = candidate.resolve()
    if not resolved.is_relative_to(paths.config_dir):
        raise ConfigInvalid.for_problem(
            path.stem or "config",
            "path",
            f"must point inside the config folder, got {path.as_posix()}",
        )
    return resolved
