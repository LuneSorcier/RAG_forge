from pathlib import Path

import pytest

from m15_pipeline.contracts import (
    BuildCommand,
    ConfirmPlanCommand,
    DoctorCommand,
    InspectCommand,
    QueryCommand,
    ResumeCommand,
)
from m16_cli.contracts import (
    DEFAULT_DEMO_PROMPT,
    INVALID_DEPTH_MESSAGE,
    CliUsageError,
    HelpAction,
    InitAction,
    PipelineAction,
    SelfTestAction,
)
from m16_cli.parser import parse_cli_args


def test_parse_init_and_help() -> None:
    assert parse_cli_args(["init"]) == InitAction()
    help_action = parse_cli_args(["--help"])
    assert isinstance(help_action, HelpAction)
    assert "rag-forge" in help_action.text


def test_parse_build_with_defaults_and_demo_prompt() -> None:
    action = parse_cli_args(["build", "--demo", "standard"])
    assert action == PipelineAction(
        command=BuildCommand(
            prompt=DEFAULT_DEMO_PROMPT,
            depth_profile=None,
            execution_mode=None,
            search_languages=None,
            demo="standard",
        )
    )


def test_parse_build_full_options() -> None:
    action = parse_cli_args(
        [
            "build",
            "--prompt",
            "Hybrid RAG",
            "--depth",
            "deep",
            "--mode",
            "review_plan",
            "--languages",
            "en,ja,ru,en",
            "--demo",
            "handoff",
        ]
    )
    assert action == PipelineAction(
        command=BuildCommand(
            prompt="Hybrid RAG",
            depth_profile="deep",
            execution_mode="review_plan",
            search_languages=("en", "ja", "ru"),
            demo="handoff",
        )
    )


def test_parse_build_refuses_invalid_depth() -> None:
    with pytest.raises(CliUsageError, match=INVALID_DEPTH_MESSAGE):
        parse_cli_args(["build", "--prompt", "Hybrid RAG", "--depth", "huge"])
    with pytest.raises(CliUsageError, match=INVALID_DEPTH_MESSAGE):
        parse_cli_args(["build", "--depth", "huge"])


def test_parse_build_refuses_unknown_language() -> None:
    with pytest.raises(CliUsageError, match="unknown language code: xx"):
        parse_cli_args(["build", "--prompt", "Hybrid RAG", "--languages", "xx"])
    with pytest.raises(CliUsageError, match="unknown language code: xx"):
        parse_cli_args(["build", "--prompt", "Hybrid RAG", "--languages", "en,xx"])


def test_parse_build_refuses_invalid_mode_demo_and_missing_prompt() -> None:
    with pytest.raises(CliUsageError, match="mode must be full_auto or review_plan"):
        parse_cli_args(["build", "--prompt", "Hybrid RAG", "--mode", "manual"])
    with pytest.raises(CliUsageError, match="demo must be standard or handoff"):
        parse_cli_args(["build", "--demo", "other"])
    with pytest.raises(CliUsageError, match="build requires --prompt"):
        parse_cli_args(["build"])


def test_parse_resume_confirm_query_inspect_doctor_selftest() -> None:
    assert parse_cli_args(["resume", "my-pack", "--mode", "review_plan"]) == PipelineAction(
        command=ResumeCommand(topic_slug="my-pack", execution_mode="review_plan")
    )
    assert parse_cli_args(["confirm", "my-pack", "--uncheck", "2,5,2"]) == PipelineAction(
        command=ConfirmPlanCommand(topic_slug="my-pack", excluded_numbers=(2, 5))
    )
    assert parse_cli_args(["query", "my-pack", "hybrid search", "--top-k", "4"]) == PipelineAction(
        command=QueryCommand(topic_slug="my-pack", query_text="hybrid search", top_k=4)
    )
    assert parse_cli_args(["inspect", "my-pack"]) == PipelineAction(
        command=InspectCommand(topic_slug="my-pack")
    )
    assert parse_cli_args(["doctor", "--provision"]) == PipelineAction(
        command=DoctorCommand(provision=True)
    )
    assert parse_cli_args(
        ["self-test", "--root", "tmp_root", "--cache-root", "tmp_cache", "--report", "rep.json"]
    ) == SelfTestAction(
        root=Path("tmp_root"),
        cache_root=Path("tmp_cache"),
        report=Path("rep.json"),
    )


def test_parse_refuses_bad_uncheck_top_k_and_blank_query() -> None:
    with pytest.raises(CliUsageError, match="uncheck must be comma-separated positive integers"):
        parse_cli_args(["confirm", "my-pack", "--uncheck", "0,2"])
    with pytest.raises(CliUsageError, match="top-k must be a positive integer"):
        parse_cli_args(["query", "my-pack", "hybrid search", "--top-k", "0"])
    with pytest.raises(CliUsageError, match="query text must not be empty"):
        parse_cli_args(["query", "my-pack", "   "])
