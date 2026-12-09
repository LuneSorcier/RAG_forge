import ast
from pathlib import Path

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.discovery import (
    MODULE_DIR_PATTERN,
    find_module_package_dir,
    list_module_dirs,
)

LOGIC_EXTENSIONS: frozenset[str] = frozenset(
    {".py", ".pyi", ".bat", ".cmd", ".ps1", ".sh", ".command", ".js"}
)
ALLOWED_ROOT_LAUNCHERS: frozenset[str] = frozenset({"run.bat", "run.sh", "run.command"})
MAX_LAUNCHER_LINES: int = 40
MAX_FILE_LINES: int = 300
MAX_FUNCTION_LINES: int = 40
MIN_IDENTIFIER_LENGTH: int = 3


def _layout_violation(rel_posix: str, detail: str) -> GateViolation:
    return GateViolation(
        rule_id="MODULE_LAYOUT",
        file_path=rel_posix,
        line_number=1,
        column_number=1,
        detail=detail,
    )


def _check_root_logic_files(
    repo_root: Path,
    tracked_files: tuple[Path, ...],
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for file_path in tracked_files:
        rel_path = file_path.relative_to(repo_root)
        rel_posix = rel_path.as_posix()
        if rel_path.parts and rel_path.parts[0] == "modules":
            continue
        if file_path.suffix.lower() not in LOGIC_EXTENSIONS:
            continue
        if rel_posix not in ALLOWED_ROOT_LAUNCHERS:
            violations.append(
                _layout_violation(rel_posix, "Logic file outside modules/ is forbidden")
            )
            continue
        line_count = len(file_path.read_text(encoding="utf-8").splitlines())
        if line_count > MAX_LAUNCHER_LINES:
            violations.append(
                _layout_violation(
                    rel_posix,
                    f"Launcher exceeds {MAX_LAUNCHER_LINES} lines ({line_count})",
                )
            )
    return violations


def _check_package_contents(
    repo_root: Path,
    module_dir: Path,
    folder_num: str,
) -> list[GateViolation]:
    rel_dir = module_dir.relative_to(repo_root).as_posix()
    pkg_dir = find_module_package_dir(module_dir)
    if pkg_dir is None:
        return [_layout_violation(rel_dir, "Missing src/mNN_<package>/ directory")]
    violations: list[GateViolation] = []
    if not pkg_dir.name.startswith(f"m{folder_num}_"):
        violations.append(
            _layout_violation(
                pkg_dir.relative_to(repo_root).as_posix(),
                f"Package name {pkg_dir.name} does not match module number M{folder_num}",
            )
        )
    init_file = pkg_dir / "__init__.py"
    if not init_file.is_file():
        violations.append(_layout_violation(rel_dir, "Missing __init__.py"))
    elif init_file.read_text(encoding="utf-8").strip():
        violations.append(
            _layout_violation(
                init_file.relative_to(repo_root).as_posix(),
                "__init__.py must be empty",
            )
        )
    violations.extend(
        _layout_violation(rel_dir, f"Missing {pkg_dir.name}/{required}")
        for required in ("py.typed", "contracts.py", "api.py")
        if not (pkg_dir / required).is_file()
    )
    return violations


def _check_single_module_layout(repo_root: Path, module_dir: Path) -> list[GateViolation]:
    rel_dir = module_dir.relative_to(repo_root).as_posix()
    match = MODULE_DIR_PATTERN.match(module_dir.name)
    if match is None:
        return [_layout_violation(rel_dir, "Module folder name must match ^M\\d{2}_[a-z0-9_]+$")]
    violations: list[GateViolation] = []
    if not (module_dir / "pyproject.toml").is_file():
        violations.append(_layout_violation(rel_dir, "Missing module pyproject.toml"))
    violations.extend(_check_package_contents(repo_root, module_dir, match.group(1)))
    if not (module_dir / "tests" / "acceptance.golden.txt").is_file():
        violations.append(_layout_violation(rel_dir, "Missing tests/acceptance.golden.txt"))
    logs_dir = module_dir / "agent-logs"
    if not logs_dir.is_dir() or not list(logs_dir.glob("*.md")):
        violations.append(_layout_violation(rel_dir, "Missing agent-logs/*.md entry"))
    return violations


def check_module_layout(
    repo_root: Path,
    tracked_files: tuple[Path, ...],
    target_dirs: tuple[Path, ...],
    *,
    check_root: bool,
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    if check_root:
        violations.extend(_check_root_logic_files(repo_root, tracked_files))
    dirs_to_check = target_dirs if target_dirs else list_module_dirs(repo_root)
    for module_dir in dirs_to_check:
        violations.extend(_check_single_module_layout(repo_root, module_dir))
    return violations


def _check_short_name(
    rel_posix: str,
    name: str,
    line_num: int,
    col_num: int,
) -> GateViolation | None:
    if name == "_" or len(name) >= MIN_IDENTIFIER_LENGTH:
        return None
    return GateViolation(
        rule_id="READABILITY_LIMITS",
        file_path=rel_posix,
        line_number=line_num,
        column_number=col_num,
        detail=f"Identifier '{name}' is shorter than {MIN_IDENTIFIER_LENGTH} characters",
    )


def _check_module_constants(rel_posix: str, tree: ast.Module) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for stmt in tree.body:
        names: list[tuple[str, int, int]] = []
        if isinstance(stmt, ast.Assign):
            names = [
                (target.id, target.lineno, target.col_offset + 1)
                for target in stmt.targets
                if isinstance(target, ast.Name)
            ]
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            names = [(stmt.target.id, stmt.target.lineno, stmt.target.col_offset + 1)]
        for name, line_num, col_num in names:
            hit = _check_short_name(rel_posix, name, line_num, col_num)
            if hit is not None:
                violations.append(hit)
    return violations


def _check_ast_definitions(rel_posix: str, tree: ast.Module) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_line = node.end_lineno or node.lineno
            func_lines = end_line - node.lineno + 1
            if func_lines > MAX_FUNCTION_LINES:
                detail = f"Function '{node.name}' exceeds {MAX_FUNCTION_LINES} lines ({func_lines})"
                violations.append(
                    GateViolation(
                        rule_id="READABILITY_LIMITS",
                        file_path=rel_posix,
                        line_number=node.lineno,
                        column_number=node.col_offset + 1,
                        detail=detail,
                    )
                )
            hit = _check_short_name(rel_posix, node.name, node.lineno, node.col_offset + 1)
            if hit is not None:
                violations.append(hit)
        elif isinstance(node, ast.ClassDef):
            hit = _check_short_name(rel_posix, node.name, node.lineno, node.col_offset + 1)
            if hit is not None:
                violations.append(hit)
    return violations


def _check_file_readability(repo_root: Path, file_path: Path) -> list[GateViolation]:
    rel_posix = file_path.relative_to(repo_root).as_posix()
    text = file_path.read_text(encoding="utf-8")
    violations: list[GateViolation] = []
    line_count = len(text.splitlines())
    if line_count > MAX_FILE_LINES:
        violations.append(
            GateViolation(
                rule_id="READABILITY_LIMITS",
                file_path=rel_posix,
                line_number=MAX_FILE_LINES + 1,
                column_number=1,
                detail=f"File exceeds {MAX_FILE_LINES} lines ({line_count})",
            )
        )
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return violations
    violations.extend(_check_module_constants(rel_posix, tree))
    violations.extend(_check_ast_definitions(rel_posix, tree))
    return violations


def check_readability_limits(
    repo_root: Path,
    tracked_files: tuple[Path, ...],
    target_dirs: tuple[Path, ...],
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for file_path in tracked_files:
        if file_path.suffix != ".py":
            continue
        if target_dirs and not any(file_path.is_relative_to(mod_dir) for mod_dir in target_dirs):
            continue
        if file_path.relative_to(repo_root).parts[0] != "modules":
            continue
        violations.extend(_check_file_readability(repo_root, file_path))
    return violations
