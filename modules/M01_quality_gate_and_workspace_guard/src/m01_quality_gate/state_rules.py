import ast
from pathlib import Path

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.discovery import module_number_from_name

RUNTIME_FOLDER_LITERALS: frozenset[str] = frozenset(
    {".staging", "knowledge-bases", "app-runtime-logs", "agent-logs", ".runtime"}
)
ALLOWED_CALL_NAMES: frozenset[str] = frozenset({"MappingProxyType", "NewType", "frozenset"})
MIN_MODULE_PATH_PARTS: int = 2


def _state_violation(rel_posix: str, node: ast.AST, detail: str) -> GateViolation:
    return GateViolation(
        rule_id="NO_SHARED_MUTABLE_STATE",
        file_path=rel_posix,
        line_number=getattr(node, "lineno", 1),
        column_number=getattr(node, "col_offset", 0) + 1,
        detail=detail,
    )


def _is_re_compile(node: ast.Call) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "compile"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
    )


def _is_allowed_call(node: ast.Call, *, in_class: bool) -> bool:
    if isinstance(node.func, ast.Name) and node.func.id in ALLOWED_CALL_NAMES:
        return True
    if _is_re_compile(node):
        return True
    return in_class and isinstance(node.func, ast.Name) and node.func.id == "Field"


def _is_allowed_value(node: ast.expr, *, in_class: bool) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float, str, bytes, bool)) or node.value is None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return isinstance(node.operand, ast.Constant) and isinstance(
            node.operand.value, (int, float)
        )
    if isinstance(node, ast.Tuple):
        return all(_is_allowed_value(elt, in_class=in_class) for elt in node.elts)
    return isinstance(node, ast.Call) and _is_allowed_call(node, in_class=in_class)


def _assign_targets(stmt: ast.Assign | ast.AnnAssign) -> list[str]:
    if isinstance(stmt, ast.AnnAssign):
        return [stmt.target.id] if isinstance(stmt.target, ast.Name) else []
    return [target.id for target in stmt.targets if isinstance(target, ast.Name)]


def _check_block_assignments(
    rel_posix: str,
    body: list[ast.stmt],
    *,
    in_class: bool,
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            violations.extend(_check_block_assignments(rel_posix, stmt.body, in_class=True))
            continue
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            continue
        names = _assign_targets(stmt)
        if "model_config" in names:
            violations.append(_state_violation(rel_posix, stmt, "model_config is forbidden"))
            continue
        if stmt.value is None:
            continue
        if not _is_allowed_value(stmt.value, in_class=in_class):
            violations.append(
                _state_violation(
                    rel_posix,
                    stmt,
                    "Disallowed module-level or class-level mutable assignment",
                )
            )
    return violations


def _is_forbidden_runtime_literal(value: str) -> bool:
    if value in RUNTIME_FOLDER_LITERALS:
        return True
    return any(value.startswith((f"{name}/", f"{name}\\")) for name in RUNTIME_FOLDER_LITERALS)


def _is_exempt_from_literal_ban(rel_path: Path) -> bool:
    parts = rel_path.parts
    if len(parts) < MIN_MODULE_PATH_PARTS or parts[0] != "modules":
        return True
    if module_number_from_name(parts[1]) in {1, 2}:
        return True
    return "tests" in parts or "selftest" in parts or rel_path.name == "selftest.py"


def _check_file_shared_state(repo_root: Path, file_path: Path) -> list[GateViolation]:
    rel_path = file_path.relative_to(repo_root)
    rel_posix = rel_path.as_posix()
    try:
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
    except SyntaxError:
        return []
    violations = _check_block_assignments(rel_posix, tree.body, in_class=False)
    check_literals = not _is_exempt_from_literal_ban(rel_path)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            violations.append(_state_violation(rel_posix, node, "global/nonlocal is forbidden"))
        elif (
            check_literals
            and isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and _is_forbidden_runtime_literal(node.value)
        ):
            violations.append(
                _state_violation(
                    rel_posix,
                    node,
                    f"Hardcoded runtime folder literal '{node.value}' is forbidden outside M01/M02",
                )
            )
    return violations


def check_shared_mutable_state(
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
        violations.extend(_check_file_shared_state(repo_root, file_path))
    return violations
