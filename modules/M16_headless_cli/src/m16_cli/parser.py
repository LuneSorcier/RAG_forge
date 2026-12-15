from __future__ import annotations

import argparse
import io
import os
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal, NoReturn

from pydantic import SecretStr

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from m15_pipeline.contracts import PipelineCommand

from m02_runtime.contracts import (
    SUPPORTED_LANGUAGES,
    DepthProfileName,
    ExecutionMode,
    LanguageCode,
    normalize_contact_email,
)
from m15_pipeline.contracts import (
    BuildCommand,
    ConfirmPlanCommand,
    DoctorCommand,
    InspectCommand,
    QueryCommand,
    ResumeCommand,
)
from m16_cli.contracts import (
    CONTACT_EMAIL_ENV_VAR,
    DEFAULT_DEMO_PROMPT,
    CliUsageError,
    HelpAction,
    InitAction,
    ParsedCliAction,
    PipelineAction,
    SelfTestAction,
)

DEPTH_MAP: MappingProxyType[str, DepthProfileName] = MappingProxyType(
    {
        "quick": "quick",
        "standard": "standard",
        "deep": "deep",
        "mariana_deep": "mariana_deep",
    }
)
MODE_MAP: MappingProxyType[str, ExecutionMode] = MappingProxyType(
    {"full_auto": "full_auto", "review_plan": "review_plan"}
)
DEMO_MAP: MappingProxyType[str, Literal["standard", "handoff"]] = MappingProxyType(
    {"standard": "standard", "handoff": "handoff"}
)
LANGUAGE_MAP: MappingProxyType[str, LanguageCode] = MappingProxyType(
    {code: code for code in SUPPORTED_LANGUAGES}
)


class _HelpCapturedError(Exception):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


class _SilentArgumentParser(argparse.ArgumentParser):
    def __init__(self, prog: str | None = None, *, help_buffer: io.StringIO | None = None) -> None:
        self._help_buffer = help_buffer if help_buffer is not None else io.StringIO()
        super().__init__(prog=prog)

    def _print_message(self, message: str, file: object = None) -> None:
        _ = file
        self._help_buffer.write(message)

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        if message:
            self._help_buffer.write(message)
        if status == 0:
            raise _HelpCapturedError(self._help_buffer.getvalue())
        raise CliUsageError.parser_error(self._help_buffer.getvalue().strip())

    def error(self, message: str) -> NoReturn:
        raise CliUsageError.parser_error(message)


def _add_build_subparser(subparsers: argparse._SubParsersAction[_SilentArgumentParser]) -> None:
    build = subparsers.add_parser("build", help="Build a Knowledge Pack")
    build.add_argument("--prompt", default=None)
    build.add_argument("--depth", default=None)
    build.add_argument("--mode", default=None)
    build.add_argument("--languages", default=None)
    build.add_argument("--demo", default=None)
    build.add_argument("--contact-email", default=None)


def _build_parser(help_buffer: io.StringIO) -> _SilentArgumentParser:
    parser = _SilentArgumentParser(prog="rag-forge", help_buffer=help_buffer)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Configure the AI service")
    _add_build_subparser(sub)
    resume = sub.add_parser("resume", help="Resume an existing pack")
    resume.add_argument("topic_slug")
    resume.add_argument("--mode", default=None)
    resume.add_argument("--contact-email", default=None)
    confirm = sub.add_parser("confirm", help="Confirm a Review-Plan build")
    confirm.add_argument("topic_slug")
    confirm.add_argument("--uncheck", default=None)
    query = sub.add_parser("query", help="Search a Knowledge Pack")
    query.add_argument("topic_slug")
    query.add_argument("query_text")
    query.add_argument("--top-k", type=int, default=None)
    inspect_cmd = sub.add_parser("inspect", help="Inspect a Knowledge Pack")
    inspect_cmd.add_argument("topic_slug")
    doctor = sub.add_parser("doctor", help="Check runtime requirements")
    doctor.add_argument("--provision", action="store_true")
    selftest = sub.add_parser("self-test", help="Run the M16 acceptance self-test")
    selftest.add_argument("--root", type=Path, required=True)
    selftest.add_argument("--cache-root", type=Path, default=None)
    selftest.add_argument("--report", type=Path, required=True)
    return parser


def _parse_languages(raw: str | None) -> tuple[LanguageCode, ...] | None:
    if raw is None:
        return None
    seen: list[LanguageCode] = []
    for part in raw.split(","):
        code = part.strip()
        if not code or code not in LANGUAGE_MAP:
            raise CliUsageError.unknown_language(code)
        typed_code = LANGUAGE_MAP[code]
        if typed_code not in seen:
            seen.append(typed_code)
    return tuple(seen)


def _parse_uncheck(raw: str | None) -> tuple[int, ...]:
    if raw is None:
        return ()
    seen: list[int] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            raise CliUsageError.invalid_uncheck()
        try:
            number = int(token)
        except ValueError as error:
            raise CliUsageError.invalid_uncheck() from error
        if number < 1:
            raise CliUsageError.invalid_uncheck()
        if number not in seen:
            seen.append(number)
    return tuple(seen)


def _parse_depth(raw: str | None) -> DepthProfileName | None:
    if raw is None:
        return None
    if raw not in DEPTH_MAP:
        raise CliUsageError.invalid_depth()
    return DEPTH_MAP[raw]


def _parse_mode(raw: str | None) -> ExecutionMode | None:
    if raw is None:
        return None
    if raw not in MODE_MAP:
        raise CliUsageError.invalid_mode()
    return MODE_MAP[raw]


def _parse_demo(raw: str | None) -> Literal["none", "standard", "handoff"]:
    if raw is None:
        return "none"
    if raw not in DEMO_MAP:
        raise CliUsageError.invalid_demo()
    return DEMO_MAP[raw]


def _parse_contact_email(raw_flag: str | None, env: Mapping[str, str]) -> SecretStr | None:
    raw = raw_flag if raw_flag is not None else env.get(CONTACT_EMAIL_ENV_VAR)
    try:
        cleaned = normalize_contact_email(raw)
    except ValueError as error:
        raise CliUsageError.invalid_contact_email() from error
    return SecretStr(cleaned) if cleaned else None


def _build_command(parsed: argparse.Namespace, env: Mapping[str, str]) -> BuildCommand:
    depth = _parse_depth(parsed.depth)
    mode = _parse_mode(parsed.mode)
    languages = _parse_languages(parsed.languages)
    demo = _parse_demo(parsed.demo)
    contact_email = _parse_contact_email(parsed.contact_email, env)
    prompt = parsed.prompt
    if prompt is None:
        if demo == "none":
            raise CliUsageError.missing_prompt()
        prompt = DEFAULT_DEMO_PROMPT
    elif not prompt.strip():
        raise CliUsageError.missing_prompt()
    return BuildCommand(
        prompt=prompt,
        depth_profile=depth,
        execution_mode=mode,
        search_languages=languages,
        demo=demo,
        contact_email=contact_email,
    )


def _query_command(parsed: argparse.Namespace) -> QueryCommand:
    text = str(parsed.query_text).strip()
    if not text:
        raise CliUsageError.missing_query()
    top_k = parsed.top_k
    if top_k is not None and top_k < 1:
        raise CliUsageError.invalid_top_k()
    return QueryCommand(topic_slug=parsed.topic_slug, query_text=text, top_k=top_k)


def _to_pipeline_command(parsed: argparse.Namespace, env: Mapping[str, str]) -> PipelineCommand:
    cmd = parsed.command
    command: PipelineCommand
    if cmd == "build":
        command = _build_command(parsed, env)
    elif cmd == "resume":
        command = ResumeCommand(
            topic_slug=parsed.topic_slug,
            execution_mode=_parse_mode(parsed.mode),
            contact_email=_parse_contact_email(parsed.contact_email, env),
        )
    elif cmd == "confirm":
        command = ConfirmPlanCommand(
            topic_slug=parsed.topic_slug, excluded_numbers=_parse_uncheck(parsed.uncheck)
        )
    elif cmd == "query":
        command = _query_command(parsed)
    elif cmd == "inspect":
        command = InspectCommand(topic_slug=parsed.topic_slug)
    else:
        command = DoctorCommand(provision=bool(parsed.provision))
    return command


def _to_action(parsed: argparse.Namespace, env: Mapping[str, str]) -> ParsedCliAction:
    if parsed.command == "init":
        return InitAction()
    if parsed.command == "self-test":
        return SelfTestAction(root=parsed.root, cache_root=parsed.cache_root, report=parsed.report)
    return PipelineAction(command=_to_pipeline_command(parsed, env))


def parse_cli_args(argv: Sequence[str], *, env: Mapping[str, str] | None = None) -> ParsedCliAction:
    help_buffer = io.StringIO()
    parser = _build_parser(help_buffer)
    try:
        parsed = parser.parse_args(list(argv))
    except _HelpCapturedError as help_event:
        return HelpAction(text=help_event.text)
    return _to_action(parsed, os.environ if env is None else env)
