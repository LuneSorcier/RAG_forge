import ast
import re
import sys
import tomllib
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.discovery import (
    find_module_package_dir,
    list_module_dirs,
    module_number_from_name,
)

PEP503_NORMALIZER: re.Pattern[str] = re.compile(r"[-_.]+")
DEP_NAME_PATTERN: re.Pattern[str] = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
BANNED_DYNAMIC_NAMES: frozenset[str] = frozenset({"__import__", "exec", "eval"})
ALLOWED_PUBLIC_SUBMODULES: frozenset[str] = frozenset({"contracts", "api"})
FIXTURES_PREFIX_DEPTH: int = 2


@dataclass(frozen=True)
class _ModuleImportContext:
    own_num: int
    own_pkg: str
    declared_dists: frozenset[str]
    dev_dists: frozenset[str]
    workspace_pkgs: dict[str, tuple[int, str]]
    installed_pkgs: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class _FileImportFlags:
    rel_posix: str
    is_contracts: bool
    is_test: bool


def _normalize_dist(name: str) -> str:
    return PEP503_NORMALIZER.sub("-", name).lower()


def _parse_dep_names(raw_deps: list[object]) -> frozenset[str]:
    names: set[str] = set()
    for entry in raw_deps:
        if not isinstance(entry, str):
            continue
        match = DEP_NAME_PATTERN.match(entry.strip())
        if match is not None:
            names.add(_normalize_dist(match.group(1)))
    return frozenset(names)


def _load_declared_deps(pyproject_path: Path) -> frozenset[str]:
    if not pyproject_path.is_file():
        return frozenset()
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = data.get("project", {})
    if not isinstance(project, dict):
        return frozenset()
    deps = project.get("dependencies", [])
    return _parse_dep_names(deps) if isinstance(deps, list) else frozenset()


def _load_dev_deps(repo_root: Path) -> frozenset[str]:
    root_pyproject = repo_root / "pyproject.toml"
    if not root_pyproject.is_file():
        return frozenset()
    data = tomllib.loads(root_pyproject.read_text(encoding="utf-8"))
    groups = data.get("dependency-groups", {})
    if not isinstance(groups, dict):
        return frozenset()
    dev = groups.get("dev", [])
    return _parse_dep_names(dev) if isinstance(dev, list) else frozenset()


def _build_workspace_pkg_map(repo_root: Path) -> dict[str, tuple[int, str]]:
    mapping: dict[str, tuple[int, str]] = {}
    for mod_dir in list_module_dirs(repo_root):
        num = module_number_from_name(mod_dir.name)
        pkg_dir = find_module_package_dir(mod_dir)
        if num is None or pkg_dir is None:
            continue
        pyproject = mod_dir / "pyproject.toml"
        dist = _normalize_dist(pkg_dir.name)
        if pyproject.is_file():
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            project = data.get("project", {})
            if isinstance(project, dict) and isinstance(project.get("name"), str):
                dist = _normalize_dist(project["name"])
        mapping[pkg_dir.name] = (num, dist)
    return mapping


def _build_installed_pkg_map() -> dict[str, tuple[str, ...]]:
    raw = metadata.packages_distributions()
    return {pkg: tuple(_normalize_dist(dist) for dist in dists) for pkg, dists in raw.items()}


def _import_violation(rel_posix: str, node: ast.AST, detail: str) -> GateViolation:
    return GateViolation(
        rule_id="IMPORT_CONTRACT",
        file_path=rel_posix,
        line_number=getattr(node, "lineno", 1),
        column_number=getattr(node, "col_offset", 0) + 1,
        detail=detail,
    )


def _check_dynamic_calls(rel_posix: str, tree: ast.AST) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in BANNED_DYNAMIC_NAMES:
            violations.append(_import_violation(rel_posix, node, f"Banned dynamic call: {func.id}"))
        elif isinstance(func, ast.Attribute) and func.attr in {
            "import_module",
            "spec_from_file_location",
        }:
            violations.append(
                _import_violation(rel_posix, node, f"Banned dynamic call: {func.attr}")
            )
    return violations


def _validate_workspace_import(
    flags: _FileImportFlags,
    node: ast.AST,
    module_path: str,
    ctx: _ModuleImportContext,
) -> list[GateViolation]:
    parts = module_path.split(".")
    top = parts[0]
    target_num, dist_name = ctx.workspace_pkgs[top]
    violations: list[GateViolation] = []
    if target_num >= ctx.own_num:
        detail = f"Module M{ctx.own_num:02d} may not import M{target_num:02d} ({top})"
        violations.append(_import_violation(flags.rel_posix, node, detail))
    if dist_name not in ctx.declared_dists:
        violations.append(
            _import_violation(flags.rel_posix, node, f"Undeclared workspace dep: {dist_name}")
        )
    sub = parts[1] if len(parts) > 1 else ""
    allowed_subs = frozenset({"contracts"}) if flags.is_contracts else ALLOWED_PUBLIC_SUBMODULES
    if sub not in allowed_subs:
        violations.append(
            _import_violation(flags.rel_posix, node, f"Non-public submodule: {module_path}")
        )
    return violations


def _validate_third_party_import(
    flags: _FileImportFlags,
    node: ast.AST,
    top: str,
    ctx: _ModuleImportContext,
) -> list[GateViolation]:
    if flags.is_contracts and top != "pydantic":
        return [_import_violation(flags.rel_posix, node, f"contracts.py may not import {top}")]
    candidate_dists = ctx.installed_pkgs.get(top, (_normalize_dist(top),))
    allowed = ctx.declared_dists | (ctx.dev_dists if flags.is_test else frozenset())
    if not any(dist in allowed for dist in candidate_dists):
        return [_import_violation(flags.rel_posix, node, f"Undeclared third-party import: {top}")]
    return []


def _validate_single_import(
    flags: _FileImportFlags,
    node: ast.AST,
    module_path: str,
    ctx: _ModuleImportContext,
) -> list[GateViolation]:
    parts = module_path.split(".", maxsplit=2)
    top = parts[0]
    if top == ctx.own_pkg:
        bad_own = flags.is_contracts and len(parts) > 1 and parts[1] != "contracts"
        return (
            [_import_violation(flags.rel_posix, node, f"contracts.py may not import {module_path}")]
            if bad_own
            else []
        )
    if top in sys.stdlib_module_names:
        return []
    if top in ctx.workspace_pkgs:
        return _validate_workspace_import(flags, node, module_path, ctx)
    return _validate_third_party_import(flags, node, top, ctx)


def _extract_imported_modules(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module is not None:
        return [node.module]
    return []


def _check_module_imports(
    repo_root: Path,
    module_dir: Path,
    ctx: _ModuleImportContext,
    tracked_files: tuple[Path, ...],
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for file_path in tracked_files:
        if file_path.suffix != ".py" or not file_path.is_relative_to(module_dir):
            continue
        rel_mod = file_path.relative_to(module_dir)
        if (
            len(rel_mod.parts) >= FIXTURES_PREFIX_DEPTH
            and rel_mod.parts[0] == "tests"
            and rel_mod.parts[1] == "fixtures"
        ):
            continue
        flags = _FileImportFlags(
            rel_posix=file_path.relative_to(repo_root).as_posix(),
            is_contracts=file_path.name == "contracts.py",
            is_test=bool(rel_mod.parts and rel_mod.parts[0] == "tests"),
        )
        try:
            tree = ast.parse(file_path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        violations.extend(_check_dynamic_calls(flags.rel_posix, tree))
        for node in ast.walk(tree):
            for module_path in _extract_imported_modules(node):
                violations.extend(_validate_single_import(flags, node, module_path, ctx))
    return violations


def check_import_contracts(
    repo_root: Path,
    tracked_files: tuple[Path, ...],
    target_dirs: tuple[Path, ...],
) -> list[GateViolation]:
    workspace_pkgs = _build_workspace_pkg_map(repo_root)
    installed_pkgs = _build_installed_pkg_map()
    dev_dists = _load_dev_deps(repo_root)
    dirs_to_check = target_dirs if target_dirs else list_module_dirs(repo_root)
    violations: list[GateViolation] = []
    for module_dir in dirs_to_check:
        num = module_number_from_name(module_dir.name)
        pkg_dir = find_module_package_dir(module_dir)
        if num is None or pkg_dir is None:
            continue
        ctx = _ModuleImportContext(
            own_num=num,
            own_pkg=pkg_dir.name,
            declared_dists=_load_declared_deps(module_dir / "pyproject.toml"),
            dev_dists=dev_dists,
            workspace_pkgs=workspace_pkgs,
            installed_pkgs=installed_pkgs,
        )
        violations.extend(_check_module_imports(repo_root, module_dir, ctx, tracked_files))
    return violations
