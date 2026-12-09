import re

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.js_lexer import find_js_comments

BATCH_COMMENT_PATTERN: re.Pattern[str] = re.compile(
    r"(?:^|(?:&&|\|\||&))\s*(?:@?rem(?:\s|$)|::)",
    re.IGNORECASE,
)
SHELL_WORD_BOUNDARIES: frozenset[str] = frozenset(" \t;|&(")
BASH_SHEBANG: str = "#!/usr/bin/env bash"


def _strip_double_quotes(line: str) -> str:
    in_quotes = False
    chars: list[str] = []
    for char in line:
        if char == '"':
            in_quotes = not in_quotes
            chars.append(" ")
        else:
            chars.append(" " if in_quotes else char)
    return "".join(chars)


def scan_batch_comments(rel_posix: str, text: str) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for index, line in enumerate(text.splitlines(), start=1):
        match = BATCH_COMMENT_PATTERN.search(_strip_double_quotes(line))
        if match is not None:
            violations.append(
                GateViolation(
                    rule_id="NO_SCRIPT_COMMENT",
                    file_path=rel_posix,
                    line_number=index,
                    column_number=match.start() + 1,
                    detail="Batch script comment is forbidden",
                )
            )
    return violations


def _find_shell_comment_col(line: str) -> int | None:
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char == "#" and (index == 0 or line[index - 1] in SHELL_WORD_BOUNDARIES):
            return index + 1
    return None


def scan_shell_comments(rel_posix: str, text: str) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for index, line in enumerate(text.splitlines(), start=1):
        if index == 1 and line == BASH_SHEBANG:
            continue
        col = _find_shell_comment_col(line)
        if col is not None:
            violations.append(
                GateViolation(
                    rule_id="NO_SCRIPT_COMMENT",
                    file_path=rel_posix,
                    line_number=index,
                    column_number=col,
                    detail="Shell script comment is forbidden",
                )
            )
    return violations


def scan_ps1_comments(rel_posix: str, text: str) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for index, line in enumerate(text.splitlines(), start=1):
        block_col = line.find("<#")
        if block_col >= 0:
            violations.append(
                GateViolation(
                    rule_id="NO_SCRIPT_COMMENT",
                    file_path=rel_posix,
                    line_number=index,
                    column_number=block_col + 1,
                    detail="PowerShell block comment is forbidden",
                )
            )
            continue
        col = _find_shell_comment_col(line)
        if col is not None:
            violations.append(
                GateViolation(
                    rule_id="NO_SCRIPT_COMMENT",
                    file_path=rel_posix,
                    line_number=index,
                    column_number=col,
                    detail="PowerShell comment is forbidden",
                )
            )
    return violations


def scan_html_comments(rel_posix: str, text: str) -> list[GateViolation]:
    pos = text.find("<!--")
    if pos < 0:
        return []
    return [
        GateViolation(
            rule_id="NO_WEB_ASSET_COMMENT",
            file_path=rel_posix,
            line_number=text.count("\n", 0, pos) + 1,
            column_number=1,
            detail="HTML comment is forbidden",
        )
    ]


def scan_css_comments(rel_posix: str, text: str) -> list[GateViolation]:
    pos = text.find("/*")
    if pos < 0:
        return []
    return [
        GateViolation(
            rule_id="NO_WEB_ASSET_COMMENT",
            file_path=rel_posix,
            line_number=text.count("\n", 0, pos) + 1,
            column_number=1,
            detail="CSS comment is forbidden",
        )
    ]


def scan_js_comments(rel_posix: str, text: str) -> list[GateViolation]:
    return [
        GateViolation(
            rule_id="NO_WEB_ASSET_COMMENT",
            file_path=rel_posix,
            line_number=line_num,
            column_number=col_num,
            detail=detail,
        )
        for line_num, col_num, detail in find_js_comments(text)
    ]
