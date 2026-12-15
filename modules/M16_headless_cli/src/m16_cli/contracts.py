from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal, Protocol, Self

from pydantic import BaseModel, Field

from m02_runtime.contracts import INVALID_CONTACT_EMAIL_MESSAGE
from m15_pipeline.contracts import PipelineCommand

MODULE_ID: str = "M16"
INVALID_DEPTH_MESSAGE: str = "depth must be quick, standard, deep or mariana_deep"
INVALID_MODE_MESSAGE: str = "mode must be full_auto or review_plan"
INVALID_DEMO_MESSAGE: str = "demo must be standard or handoff"
INVALID_UNCHECK_MESSAGE: str = "uncheck must be comma-separated positive integers"
INVALID_TOP_K_MESSAGE: str = "top-k must be a positive integer"
INVALID_PRESET_MESSAGE: str = "preset must be ollama_local, openai, gemini, openrouter or custom"
DEFAULT_DEMO_PROMPT: str = "Offline Hybrid RAG"
CONTACT_EMAIL_ENV_VAR: str = "RAG_FORGE_CONTACT_EMAIL"

type ExitCode = Literal[0, 1]
type SecretReader = Callable[[str], str]


class CliUsageError(ValueError):
    @classmethod
    def invalid_depth(cls) -> Self:
        return cls(INVALID_DEPTH_MESSAGE)

    @classmethod
    def unknown_language(cls, code: str) -> Self:
        return cls(f"unknown language code: {code}")

    @classmethod
    def invalid_mode(cls) -> Self:
        return cls(INVALID_MODE_MESSAGE)

    @classmethod
    def invalid_demo(cls) -> Self:
        return cls(INVALID_DEMO_MESSAGE)

    @classmethod
    def invalid_uncheck(cls) -> Self:
        return cls(INVALID_UNCHECK_MESSAGE)

    @classmethod
    def invalid_top_k(cls) -> Self:
        return cls(INVALID_TOP_K_MESSAGE)

    @classmethod
    def invalid_preset(cls) -> Self:
        return cls(INVALID_PRESET_MESSAGE)

    @classmethod
    def invalid_contact_email(cls) -> Self:
        return cls(INVALID_CONTACT_EMAIL_MESSAGE)

    @classmethod
    def missing_prompt(cls) -> Self:
        return cls("build requires --prompt unless --demo is set")

    @classmethod
    def missing_query(cls) -> Self:
        return cls("query text must not be empty")

    @classmethod
    def missing_field(cls, name: str) -> Self:
        return cls(f"{name} must not be empty")

    @classmethod
    def parser_error(cls, message: str) -> Self:
        return cls(message)


class CliTerminal(Protocol):
    def write_line(self, text: str) -> None: ...

    def read_line(self, prompt_text: str) -> str: ...

    def read_secret(self, prompt_text: str) -> str: ...

    def read_handoff_line(self, prompt_text: str, timeout_seconds: float) -> str | None: ...


class InitAction(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["init"] = "init"


class PipelineAction(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["pipeline"] = "pipeline"
    command: PipelineCommand


class SelfTestAction(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["self_test"] = "self_test"
    root: Path
    cache_root: Path | None = None
    report: Path


class HelpAction(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["help"] = "help"
    text: str


type ParsedCliAction = Annotated[
    InitAction | PipelineAction | SelfTestAction | HelpAction,
    Field(discriminator="kind"),
]
