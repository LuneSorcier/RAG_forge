import pytest
from pydantic import TypeAdapter, ValidationError

from m02_runtime.contracts import RunId
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSettings,
    ConfigureLlmCommand,
    ConfirmPlanCommand,
    OperatorNotice,
    PipelineCommand,
    PipelineEvent,
    QueryCommand,
    SourceFinished,
    StageChanged,
)


def test_commands_are_chosen_by_kind() -> None:
    adapter: TypeAdapter[PipelineCommand] = TypeAdapter(PipelineCommand)
    build = adapter.validate_python({"kind": "build", "prompt": "Offline Hybrid RAG"})
    confirm = adapter.validate_python(
        {"kind": "confirm_plan", "topic_slug": "demo-x", "excluded_numbers": [2, 5]}
    )
    assert isinstance(build, BuildCommand)
    assert build.demo == "none"
    assert isinstance(confirm, ConfirmPlanCommand)
    assert confirm.excluded_numbers == (2, 5)


def test_unknown_command_kind_is_refused() -> None:
    adapter: TypeAdapter[PipelineCommand] = TypeAdapter(PipelineCommand)
    with pytest.raises(ValidationError):
        adapter.validate_python({"kind": "explode"})


def test_events_round_trip_through_json() -> None:
    adapter: TypeAdapter[PipelineEvent] = TypeAdapter(PipelineEvent)
    event = SourceFinished(
        run_id=RunId("20261212T000000Z-selftest-abcd"),
        job_id=None,
        staging_files_active=1,
        number=4,
        title="Login page",
        outcome="rejected",
        reason_code="REJECTED_HTML_ERROR_PAGE",
    )
    restored = adapter.validate_json(adapter.dump_json(event))
    assert restored == event
    stage = adapter.validate_python(
        {
            "kind": "stage_changed",
            "run_id": "r",
            "job_id": "j",
            "staging_files_active": 0,
            "stage": "rank",
        }
    )
    assert isinstance(stage, StageChanged)


def test_build_settings_defaults_match_the_calibration() -> None:
    settings = BuildSettings()
    assert settings.min_topic_similarity == pytest.approx(0.30)
    assert settings.fallback_min_topic_similarity == pytest.approx(0.50)
    assert settings.topic_check_skip_languages == ("yo",)
    assert settings.default_execution_mode == "full_auto"


def test_api_key_is_hidden_in_command_text() -> None:
    command = ConfigureLlmCommand.model_validate(
        {"preset": "openai", "model": "gpt-test", "api_key": "sk-hidden-value-123"}
    )
    assert "sk-hidden-value-123" not in repr(command)
    assert "sk-hidden-value-123" not in command.model_dump_json()


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf")])
def test_topic_similarity_refuses_booleans_and_non_finite_numbers(value: object) -> None:
    with pytest.raises(ValidationError):
        BuildSettings.model_validate({"min_topic_similarity": value})
    with pytest.raises(ValidationError):
        BuildSettings.model_validate({"fallback_min_topic_similarity": value})


@pytest.mark.parametrize("value", [True, False, 0, -1])
def test_top_k_refuses_booleans_and_non_positive_numbers(value: object) -> None:
    with pytest.raises(ValidationError):
        QueryCommand.model_validate({"topic_slug": "x", "query_text": "q", "top_k": value})


@pytest.mark.parametrize("value", [[True], [False], [0], [-2], [1, 0]])
def test_excluded_numbers_refuse_booleans_and_non_positive_numbers(value: list[object]) -> None:
    with pytest.raises(ValidationError):
        ConfirmPlanCommand.model_validate({"topic_slug": "x", "excluded_numbers": value})


def test_notice_timeout_and_staging_count_refuse_booleans() -> None:
    fields = {"handoff_id": "h", "title": "t", "page_url": "u", "instruction": "i"}
    with pytest.raises(ValidationError):
        OperatorNotice.model_validate({**fields, "timeout_seconds": True})
    with pytest.raises(ValidationError):
        StageChanged.model_validate(
            {"run_id": "r", "job_id": None, "staging_files_active": True, "stage": "plan"}
        )
