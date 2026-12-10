import pytest
from pydantic import ValidationError

from m07_scholarly.contracts import ScholarlyProviderSettings


def test_scholarly_settings_defaults() -> None:
    settings = ScholarlyProviderSettings()
    assert settings.core_api_key_secret == "RAG_FORGE_CORE_API_KEY"
    assert settings.semantic_scholar_api_key_secret == "RAG_FORGE_SEMANTIC_SCHOLAR_API_KEY"


def test_scholarly_settings_rejects_extra_and_control_chars() -> None:
    with pytest.raises(ValidationError):
        ScholarlyProviderSettings.model_validate({"unknown_key": "value"})
    with pytest.raises(ValidationError):
        ScholarlyProviderSettings(core_api_key_secret="BAD\nNAME")
    with pytest.raises(ValidationError):
        ScholarlyProviderSettings(semantic_scholar_api_key_secret="   ")
