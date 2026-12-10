import hashlib
import re
from pathlib import Path
from typing import Self

from pathspec import GitIgnoreSpec

ALWAYS_SKIPPED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".runtime",
        ".staging",
        "knowledge-bases",
        "app-runtime-logs",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }
)

MODULE_DIR_PATTERN: re.Pattern[str] = re.compile(r"^M(\d{2})_([a-z0-9_]+)$")
MODULE_ID_PATTERN: re.Pattern[str] = re.compile(r"^M(\d{2})$")


class ModuleResolutionError(ValueError):
    @classmethod
    def invalid_id(cls, module_id: str) -> Self:
        return cls(f"Invalid module id '{module_id}': must match ^M\\d{{2}}$")

    @classmethod
    def not_built(cls, module_id: str) -> Self:
        return cls(f"Not available yet: module {module_id} is not built")


def normalize_lf_bytes(raw_bytes: bytes) -> bytes:
    return raw_bytes.replace(b"\r\n", b"\n")


def load_gitignore_spec(repo_root: Path) -> GitIgnoreSpec:
    gitignore_path = repo_root / ".gitignore"
    if not gitignore_path.is_file():
        return GitIgnoreSpec.from_lines(())
    lines = gitignore_path.read_text(encoding="utf-8").splitlines()
    return GitIgnoreSpec.from_lines(lines)


def _is_skipped_relative(rel_posix: str, parts: tuple[str, ...], spec: GitIgnoreSpec) -> bool:
    if any(part in ALWAYS_SKIPPED_DIRS for part in parts):
        return True
    if any(part.endswith((".pyc", ".pyo", ".pyd")) for part in parts):
        return True
    return spec.match_file(rel_posix)


def _is_skipped_dir(rel_dir: Path, dir_name: str, spec: GitIgnoreSpec) -> bool:
    if dir_name in ALWAYS_SKIPPED_DIRS:
        return True
    rel_posix = (rel_dir / dir_name).as_posix() if rel_dir != Path() else dir_name
    return spec.match_file(f"{rel_posix}/")


def iter_tracked_files(repo_root: Path) -> tuple[Path, ...]:
    spec = load_gitignore_spec(repo_root)
    collected: list[Path] = []
    for dir_path, dir_names, file_names in repo_root.walk():
        rel_dir = dir_path.relative_to(repo_root)
        dir_names[:] = sorted(
            name for name in dir_names if not _is_skipped_dir(rel_dir, name, spec)
        )
        for file_name in sorted(file_names):
            file_path = dir_path / file_name
            rel_path = file_path.relative_to(repo_root)
            if not _is_skipped_relative(rel_path.as_posix(), rel_path.parts, spec):
                collected.append(file_path)
    return tuple(sorted(collected))


def module_number_from_name(folder_name: str) -> int | None:
    match = MODULE_DIR_PATTERN.match(folder_name)
    if match is None:
        return None
    return int(match.group(1))


def list_module_dirs(repo_root: Path) -> tuple[Path, ...]:
    modules_dir = repo_root / "modules"
    if not modules_dir.is_dir():
        return ()
    dirs = [entry for entry in modules_dir.iterdir() if entry.is_dir()]
    return tuple(sorted(dirs, key=lambda item: item.name))


def find_module_dir(repo_root: Path, module_id: str) -> Path | None:
    prefix = f"{module_id}_"
    for module_dir in list_module_dirs(repo_root):
        if module_dir.name.startswith(prefix):
            return module_dir
    return None


def resolve_module_dir(
    repo_root: Path,
    module_id: str,
    *,
    require_pyproject: bool = False,
) -> Path:
    if MODULE_ID_PATTERN.fullmatch(module_id) is None:
        raise ModuleResolutionError.invalid_id(module_id)
    module_dir = find_module_dir(repo_root, module_id)
    if module_dir is None or (require_pyproject and not (module_dir / "pyproject.toml").is_file()):
        raise ModuleResolutionError.not_built(module_id)
    return module_dir


def find_module_package_dir(module_dir: Path) -> Path | None:
    src_dir = module_dir / "src"
    if not src_dir.is_dir():
        return None
    candidates = [
        entry
        for entry in sorted(src_dir.iterdir(), key=lambda item: item.name)
        if entry.is_dir() and entry.name.startswith("m")
    ]
    return candidates[0] if candidates else None


def compute_tree_hash(repo_root: Path, module_dir: Path) -> str:
    spec = load_gitignore_spec(repo_root)
    digest = hashlib.sha256()
    entries: list[tuple[str, Path]] = []
    for subdir_name in ("src", "tests"):
        subdir = module_dir / subdir_name
        if not subdir.is_dir():
            continue
        for file_path in subdir.rglob("*"):
            if not file_path.is_file():
                continue
            rel_repo = file_path.relative_to(repo_root)
            if _is_skipped_relative(rel_repo.as_posix(), rel_repo.parts, spec):
                continue
            entries.append((file_path.relative_to(module_dir).as_posix(), file_path))
    for rel_posix, file_path in sorted(entries, key=lambda item: item[0]):
        digest.update(f"{rel_posix}\n".encode())
        digest.update(normalize_lf_bytes(file_path.read_bytes()))
    return digest.hexdigest()
