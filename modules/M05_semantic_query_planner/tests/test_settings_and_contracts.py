from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.api import open_runtime
from m02_runtime.contracts import SUPPORTED_LANGUAGES, ConfigInvalid, RuntimeOpenRequest
from m05_query_planner.contracts import (
    DEFAULT_LANGUAGES_PER_PROFILE,
    EMPTY_PROMPT_MESSAGE,
    BriefSettings,
    EmptyPrompt,
    ResearchPromptInput,
)


def test_brief_settings_defaults() -> None:
    settings = BriefSettings()
    assert settings.search_languages == SUPPORTED_LANGUAGES
    assert settings.languages_per_profile == dict(DEFAULT_LANGUAGES_PER_PROFILE)
    assert settings.default_prompt_language == "en"


def test_brief_settings_partial_profile_override_fills_missing() -> None:
    settings = BriefSettings(languages_per_profile={"quick": 4})
    assert settings.languages_per_profile == {
        "quick": 4,
        "standard": 12,
        "deep": 20,
        "mariana_deep": 33,
    }


def test_brief_settings_rejects_boolean_and_non_positive_counts() -> None:
    with pytest.raises(ValidationError):
        BriefSettings.model_validate({"languages_per_profile": {"quick": True}})
    with pytest.raises(ValidationError):
        BriefSettings(languages_per_profile={"quick": 0})


def test_brief_settings_rejects_empty_languages_invalid_code_and_extra() -> None:
    with pytest.raises(ValidationError):
        BriefSettings(search_languages=())
    with pytest.raises(ValidationError):
        BriefSettings.model_validate({"search_languages": ["xx"]})
    with pytest.raises(ValidationError):
        BriefSettings.model_validate({"unknown_key": 1})


def test_empty_prompt_and_frozen_request() -> None:
    err = EmptyPrompt()
    assert str(err) == EMPTY_PROMPT_MESSAGE
    assert err.message == EMPTY_PROMPT_MESSAGE
    request = ResearchPromptInput(prompt_text="RAG", depth_profile="quick")
    field_name = "prompt_text"
    with pytest.raises(ValidationError):
        setattr(request, field_name, "changed")


def test_invalid_runtime_config_raises_config_invalid(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "runtime_config.yaml").write_text(
        'schema_version: "2.0"\nbrief:\n  languages_per_profile:\n    quick: 0\n',
        encoding="utf-8",
    )
    with (
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context,
        pytest.raises(ConfigInvalid),
    ):
        context.section("brief", BriefSettings)
