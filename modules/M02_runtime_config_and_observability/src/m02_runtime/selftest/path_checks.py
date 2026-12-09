import shutil
from dataclasses import fields
from pathlib import Path

from m02_runtime.contracts import PortablePaths, RuntimeOpenRequest
from m02_runtime.paths import build_portable_paths, runtime_path_items
from m02_runtime.selftest.report import SelfTestCheck
from m02_runtime.session import open_runtime

INSIDE_SENTENCE: str = "All 14 runtime paths are inside the app folder"
COPY_SENTENCE: str = "After copying the app to another folder, every path follows the new location"
EXPECTED_RUNTIME_PATHS: int = 14


def check_paths_inside_app(app_root: Path) -> SelfTestCheck:
    paths = build_portable_paths(app_root, None)
    items = runtime_path_items(paths)
    outside = [name for name, value in items if not value.is_relative_to(paths.repo_root)]
    inside_count = len(items) - len(outside)
    return SelfTestCheck(
        sentence=INSIDE_SENTENCE,
        passed=len(items) == EXPECTED_RUNTIME_PATHS and not outside,
        expected=f"{EXPECTED_RUNTIME_PATHS} of {EXPECTED_RUNTIME_PATHS} inside",
        actual=f"{inside_count} of {len(items)} inside, outside: {outside or 'none'}",
    )


def _relative_layout(paths: PortablePaths) -> dict[str, str]:
    return {
        field_info.name: getattr(paths, field_info.name).relative_to(paths.repo_root).as_posix()
        for field_info in fields(paths)
    }


def _open_paths_and_key(app_root: Path) -> tuple[PortablePaths, bool]:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")
    with open_runtime(request) as context:
        return (context.paths, context.secret("RAG_FORGE_LLM_API_KEY") is not None)


def check_paths_follow_copy(app_root: Path, work_dir: Path) -> SelfTestCheck:
    original = work_dir / "copy_case" / "original"
    moved = work_dir / "copy_case" / "moved"
    shutil.copytree(app_root / "config", original / "config")
    original_paths, _ = _open_paths_and_key(original)
    shutil.copytree(original, moved)
    moved_paths, moved_key_found = _open_paths_and_key(moved)
    moved_root = moved.resolve()
    all_inside = all(
        getattr(moved_paths, field_info.name).is_relative_to(moved_root)
        for field_info in fields(moved_paths)
    )
    same_layout = _relative_layout(original_paths) == _relative_layout(moved_paths)
    return SelfTestCheck(
        sentence=COPY_SENTENCE,
        passed=moved_paths.repo_root == moved_root
        and all_inside
        and same_layout
        and moved_key_found,
        expected="root=moved, all_inside=True, same_layout=True, settings_found=True",
        actual=(
            f"root={'moved' if moved_paths.repo_root == moved_root else moved_paths.repo_root}, "
            f"all_inside={all_inside}, same_layout={same_layout}, "
            f"settings_found={moved_key_found}"
        ),
    )
