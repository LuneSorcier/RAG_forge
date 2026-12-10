import pytest
from pydantic import ValidationError

from m04_embeddings.contracts import (
    DEFAULT_COSINE_FLOOR,
    DEFAULT_MODEL_ID,
    EmbeddingsSettings,
)


def test_embeddings_settings_defaults_match_spec() -> None:
    settings = EmbeddingsSettings()
    assert settings.model_id == DEFAULT_MODEL_ID
    assert settings.cosine_floor == DEFAULT_COSINE_FLOOR
    assert DEFAULT_COSINE_FLOOR == 0.85


def test_embeddings_settings_reject_blank_model_id() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(model_id="   ")


def test_embeddings_settings_reject_control_characters_in_model_id() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(model_id="intfloat\x01/multilingual-e5-small")


def test_embeddings_settings_reject_boolean_cosine_floor() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=True)


def test_embeddings_settings_reject_floor_below_zero() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=-0.1)


def test_embeddings_settings_reject_floor_at_or_above_one() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=1.0)
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=1.5)


def test_embeddings_settings_reject_nan_floor() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=float("nan"))


def test_embeddings_settings_reject_infinite_floor() -> None:
    with pytest.raises(ValidationError):
        EmbeddingsSettings(cosine_floor=float("inf"))


def test_embeddings_settings_accept_boundary_floors() -> None:
    assert EmbeddingsSettings(cosine_floor=0.0).cosine_floor == 0.0
    assert EmbeddingsSettings(cosine_floor=0.99).cosine_floor == 0.99
