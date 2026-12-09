import ast
import io
import tokenize
from collections.abc import Callable, Iterable
from pathlib import Path
from types import MappingProxyType

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedBase
from tomlkit import parse as parse_toml
from tomlkit.container import Container
from tomlkit.items import AoT, Array, Comment, Item, Table, Whitespace

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.script_web_rules import (
    scan_batch_comments,
    scan_css_comments,
    scan_html_comments,
    scan_js_comments,
    scan_ps1_comments,
    scan_shell_comments,
)

type _Scanner = Callable[[str, str], list[GateViolation]]


def _scan_python_comments(rel_posix: str, text: str) -> list[GateViolation]:
    violations: list[GateViolation] = []
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    try:
        violations.extend(
            GateViolation(
                rule_id="NO_PY_COMMENT",
                file_path=rel_posix,
                line_number=token.start[0],
                column_number=token.start[1] + 1,
                detail="Python comment is forbidden",
            )
            for token in tokens
            if token.type == tokenize.COMMENT
        )
    except tokenize.TokenError as exc:
        violations.append(
            GateViolation(
                rule_id="NO_PY_COMMENT",
                file_path=rel_posix,
                line_number=exc.args[1][0],
                column_number=exc.args[1][1] + 1,
                detail="Tokenization failed while scanning comments",
            )
        )
    return violations


def _is_string_expression(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return True
    return isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes))


def _is_discarded_string_assign(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign):
        return False
    if not _is_string_expression(node.value):
        return False
    return any(isinstance(target, ast.Name) and target.id == "_" for target in node.targets)


def _scan_python_string_statements(rel_posix: str, text: str) -> list[GateViolation]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    violations: list[GateViolation] = []
    for node in ast.walk(tree):
        is_expr = isinstance(node, ast.Expr) and _is_string_expression(node.value)
        if is_expr or _is_discarded_string_assign(node):
            line_num = getattr(node, "lineno", 1)
            col_num = getattr(node, "col_offset", 0) + 1
            violations.append(
                GateViolation(
                    rule_id="NO_PY_STRING_STATEMENT",
                    file_path=rel_posix,
                    line_number=line_num,
                    column_number=col_num,
                    detail="Standalone string statement or docstring is forbidden",
                )
            )
    return violations


def _scan_python_file(rel_posix: str, text: str) -> list[GateViolation]:
    return _scan_python_comments(rel_posix, text) + _scan_python_string_statements(rel_posix, text)


def _inspect_yaml_ca(entry: object, found: list[tuple[int, int]]) -> None:
    if entry is None:
        return
    if isinstance(entry, list):
        for nested in entry:
            _inspect_yaml_ca(nested, found)
        return
    start_mark = getattr(entry, "start_mark", None)
    if start_mark is not None:
        found.append((start_mark.line + 1, start_mark.column + 1))


def _collect_yaml_comment_tokens(node: object, found: list[tuple[int, int]]) -> None:
    if isinstance(node, CommentedBase):
        attrs = node.ca
        _inspect_yaml_ca(attrs.comment, found)
        _inspect_yaml_ca(attrs.end, found)
        for item in attrs.items.values():
            _inspect_yaml_ca(item, found)
    if isinstance(node, dict):
        for value in node.values():
            _collect_yaml_comment_tokens(value, found)
    elif isinstance(node, list):
        for element in node:
            _collect_yaml_comment_tokens(element, found)


def _scan_yaml_comments(rel_posix: str, text: str) -> list[GateViolation]:
    yaml_loader = YAML(typ="rt")
    loaded = yaml_loader.load(text)
    found: list[tuple[int, int]] = []
    _collect_yaml_comment_tokens(loaded, found)
    if loaded is None and any(line.lstrip().startswith("#") for line in text.splitlines()):
        found.append((1, 1))
    return [
        GateViolation(
            rule_id="NO_CONFIG_COMMENT",
            file_path=rel_posix,
            line_number=line_num,
            column_number=col_num,
            detail="YAML comment is forbidden",
        )
        for line_num, col_num in found
    ]


def _has_toml_array_comment(array_text: str) -> bool:
    quote: str | None = None
    escaped = False
    for ch in array_text:
        if quote is not None:
            if quote == '"' and ch == "\\" and not escaped:
                escaped = True
            else:
                if ch == quote and not escaped:
                    quote = None
                escaped = False
            continue
        if ch in {'"', "'"}:
            quote = ch
        elif ch == "#":
            return True
    return False


def _walk_toml_children(item: object, found: list[int]) -> None:
    if isinstance(item, Table):
        _walk_toml_body(item.value.body, found)
    elif isinstance(item, AoT):
        for table in item.body:
            _walk_toml_body(table.value.body, found)
    elif isinstance(item, Container):
        _walk_toml_body(item.body, found)
    elif isinstance(item, Array) and _has_toml_array_comment(item.as_string()):
        found.append(1)


def _walk_toml_item(item: object, found: list[int]) -> None:
    if isinstance(item, Whitespace):
        return
    if isinstance(item, Comment):
        found.append(1)
        return
    if isinstance(item, Item) and item.trivia.comment.strip():
        found.append(1)
    _walk_toml_children(item, found)


def _walk_toml_body(body: Iterable[tuple[object, object]], found: list[int]) -> None:
    for _, item in body:
        _walk_toml_item(item, found)


def _scan_toml_comments(rel_posix: str, text: str) -> list[GateViolation]:
    document = parse_toml(text)
    found: list[int] = []
    _walk_toml_body(document.body, found)
    if not found:
        return []
    return [
        GateViolation(
            rule_id="NO_CONFIG_COMMENT",
            file_path=rel_posix,
            line_number=1,
            column_number=1,
            detail="TOML comment is forbidden",
        )
    ]


def _scan_env_comments(rel_posix: str, text: str) -> list[GateViolation]:
    return [
        GateViolation(
            rule_id="NO_CONFIG_COMMENT",
            file_path=rel_posix,
            line_number=index,
            column_number=1,
            detail="Environment file comment is forbidden",
        )
        for index, line in enumerate(text.splitlines(), start=1)
        if line.lstrip().startswith("#")
    ]


COMMENT_SCANNERS: MappingProxyType[str, _Scanner] = MappingProxyType(
    {
        ".py": _scan_python_file,
        ".pyi": _scan_python_file,
        ".yaml": _scan_yaml_comments,
        ".yml": _scan_yaml_comments,
        ".toml": _scan_toml_comments,
        ".env": _scan_env_comments,
        ".bat": scan_batch_comments,
        ".cmd": scan_batch_comments,
        ".sh": scan_shell_comments,
        ".command": scan_shell_comments,
        ".ps1": scan_ps1_comments,
        ".html": scan_html_comments,
        ".css": scan_css_comments,
        ".js": scan_js_comments,
    }
)


def scan_file_comments(repo_root: Path, file_path: Path) -> list[GateViolation]:
    scanner = COMMENT_SCANNERS.get(file_path.suffix.lower())
    if scanner is None:
        return []
    rel_posix = file_path.relative_to(repo_root).as_posix()
    return scanner(rel_posix, file_path.read_text(encoding="utf-8"))
