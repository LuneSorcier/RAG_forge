from typing import Self

from pydantic import BaseModel, Field, field_validator

__all__ = ("ScholarlyProviderSettings",)

MIN_PRINTABLE_ASCII: int = 32
DELETE_ASCII_CODE: int = 127


class ScholarlySettingsError(ValueError):
    @classmethod
    def blank_secret_name(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not be blank")

    @classmethod
    def control_characters(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not contain control characters")


def _validate_secret_name(value: str, field_name: str) -> str:
    if any(
        ord(character) < MIN_PRINTABLE_ASCII or ord(character) == DELETE_ASCII_CODE
        for character in value
    ):
        raise ScholarlySettingsError.control_characters(field_name)
    cleaned = value.strip()
    if not cleaned:
        raise ScholarlySettingsError.blank_secret_name(field_name)
    return cleaned


class ScholarlyProviderSettings(BaseModel, frozen=True, extra="forbid"):
    core_api_key_secret: str = Field(
        default="RAG_FORGE_CORE_API_KEY",
        description="Name of the key in config/secrets.env holding the CORE API key",
    )
    semantic_scholar_api_key_secret: str = Field(
        default="RAG_FORGE_SEMANTIC_SCHOLAR_API_KEY",
        description="Name of the key in config/secrets.env holding the Semantic Scholar API key",
    )

    @field_validator("core_api_key_secret")
    @classmethod
    def _check_core_secret_name(cls, value: str) -> str:
        return _validate_secret_name(value, "core_api_key_secret")

    @field_validator("semantic_scholar_api_key_secret")
    @classmethod
    def _check_s2_secret_name(cls, value: str) -> str:
        return _validate_secret_name(value, "semantic_scholar_api_key_secret")
