from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

type GateRuleId = Literal[
    "NO_PY_COMMENT",
    "NO_PY_STRING_STATEMENT",
    "NO_CONFIG_COMMENT",
    "NO_SCRIPT_COMMENT",
    "NO_WEB_ASSET_COMMENT",
    "MODULE_LAYOUT",
    "IMPORT_CONTRACT",
    "NO_SHARED_MUTABLE_STATE",
    "READABILITY_LIMITS",
    "AGENT_LOG_CURRENT",
    "RUFF_ERROR",
    "FORMAT_ERROR",
    "MYPY_ERROR",
    "TEST_FAILURE",
    "LOCK_DRIFT",
]


class GateRequest(BaseModel, frozen=True, extra="forbid"):
    repo_root: Path = Field(description="Absolute path to the target repository root.")
    module_ids: tuple[str, ...] = Field(
        default=(),
        description="Module identifiers to check; empty means every built module.",
    )


class AcceptRequest(BaseModel, frozen=True, extra="forbid"):
    repo_root: Path = Field(description="Absolute path to the target repository root.")
    module_ids: tuple[str, ...] = Field(
        default=(),
        description="Module identifiers to judge; empty means every built module.",
    )


class NewModuleRequest(BaseModel, frozen=True, extra="forbid"):
    repo_root: Path = Field(description="Absolute path to the target repository root.")
    module_id: str = Field(description="Target module identifier in MNN format.")
    slug: str = Field(description="Lowercase snake_case folder suffix for the module.")


class GateViolation(BaseModel, frozen=True, extra="forbid"):
    rule_id: GateRuleId = Field(description="Stable identifier of the failed gate rule.")
    file_path: str = Field(description="POSIX path relative to the repository root.")
    line_number: int = Field(description="1-based line number of the violation.")
    column_number: int = Field(description="1-based column number of the violation.")
    detail: str = Field(description="Concise human-readable description of the problem.")


class GateReport(BaseModel, frozen=True, extra="forbid"):
    passed: bool = Field(description="True when violations is empty.")
    scanned_file_count: int = Field(description="Number of tracked files inspected.")
    violations: tuple[GateViolation, ...] = Field(
        default=(),
        description="Ordered tuple of all detected gate violations.",
    )


class AcceptanceCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Plain-language check sentence without status prefix.")
    passed: bool = Field(description="True when this individual check succeeded.")
    expected: str | None = Field(default=None, description="Expected value when failed.")
    actual: str | None = Field(default=None, description="Observed value when failed.")


class AcceptanceReport(BaseModel, frozen=True, extra="forbid"):
    module_id: str = Field(description="Module identifier judged by this report.")
    passed: bool = Field(description="True when every check passed and matched golden.")
    checks: tuple[AcceptanceCheck, ...] = Field(
        default=(),
        description="Ordered tuple of all acceptance check outcomes.",
    )
