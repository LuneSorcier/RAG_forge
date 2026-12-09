import re
from pathlib import Path

from m01_quality_gate.contracts import GateViolation
from m01_quality_gate.discovery import (
    MODULE_DIR_PATTERN,
    compute_tree_hash,
    list_module_dirs,
)

REQUIRED_AGENT_LOG_HEADINGS: tuple[str, ...] = (
    "Ticket",
    "Summary",
    "Files Changed",
    "Gate Result",
    "Acceptance Result",
    "Source Tree Hash",
    "Open Issues",
)
SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*\S{8,}"),
)
HEX_64_PATTERN: re.Pattern[str] = re.compile(r"\b[0-9a-f]{64}\b")


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("***", redacted)
    return redacted


def _extract_logged_tree_hash(text: str) -> str | None:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if "Source Tree Hash" not in stripped:
            continue
        inline_match = HEX_64_PATTERN.search(stripped)
        if inline_match is not None:
            return inline_match.group(0)
        for next_line in lines[index + 1 : index + 4]:
            next_match = HEX_64_PATTERN.search(next_line)
            if next_match is not None:
                return next_match.group(0)
    return None


def _extract_headings(text: str) -> set[str]:
    return {
        line.strip().lstrip("#").strip()
        for line in text.splitlines()
        if line.strip().startswith("#")
    }


def _log_violation(rel_posix: str, detail: str) -> GateViolation:
    return GateViolation(
        rule_id="AGENT_LOG_CURRENT",
        file_path=rel_posix,
        line_number=1,
        column_number=1,
        detail=detail,
    )


def _check_single_agent_log(repo_root: Path, module_dir: Path) -> list[GateViolation]:
    logs_dir = module_dir / "agent-logs"
    entries = sorted(logs_dir.glob("*.md")) if logs_dir.is_dir() else []
    if not entries:
        return [_log_violation(module_dir.relative_to(repo_root).as_posix(), "No agent-log entry")]
    latest = entries[-1]
    rel_log = latest.relative_to(repo_root).as_posix()
    text = latest.read_text(encoding="utf-8")
    violations: list[GateViolation] = []
    headings = _extract_headings(text)
    missing = [heading for heading in REQUIRED_AGENT_LOG_HEADINGS if heading not in headings]
    if missing:
        violations.append(
            _log_violation(rel_log, f"Missing required headings: {', '.join(missing)}")
        )
    if any(pattern.search(text) is not None for pattern in SECRET_PATTERNS):
        violations.append(_log_violation(rel_log, "Agent log matches a secret pattern"))
    expected_hash = compute_tree_hash(repo_root, module_dir)
    logged_hash = _extract_logged_tree_hash(text)
    if logged_hash != expected_hash:
        violations.append(
            _log_violation(
                rel_log,
                f"Stale Source Tree Hash: expected {expected_hash}, got {logged_hash}",
            )
        )
    return violations


def check_agent_logs(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[GateViolation]:
    dirs_to_check = target_dirs if target_dirs else list_module_dirs(repo_root)
    violations: list[GateViolation] = []
    for module_dir in dirs_to_check:
        if MODULE_DIR_PATTERN.match(module_dir.name) is None:
            continue
        violations.extend(_check_single_agent_log(repo_root, module_dir))
    return violations
