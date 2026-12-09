from pathlib import Path

from pydantic import BaseModel, ValidationError

from m02_runtime.contracts import RUNTIME_SCHEMA_VERSION, ConfigInvalid, JsonValue, PortablePaths
from m02_runtime.yaml_io import load_yaml_mapping, split_section_name

RUNTIME_CONFIG_LABEL: str = "runtime_config"
MAX_SHOWN_INPUT_LENGTH: int = 60


def _shown_input(raw_input: object) -> str:
    if not isinstance(raw_input, (str, int, float, bool)):
        return ""
    shown = repr(raw_input)
    if len(shown) > MAX_SHOWN_INPUT_LENGTH:
        shown = f"{shown[:MAX_SHOWN_INPUT_LENGTH]}..."
    return f", got {shown}"


def config_invalid_from(section: str, error: ValidationError) -> ConfigInvalid:
    first = error.errors()[0]
    field = ".".join(str(part) for part in first["loc"]) or "value"
    message = str(first["msg"])
    problem = f"{message[:1].lower()}{message[1:]}{_shown_input(first.get('input'))}"
    return ConfigInvalid.for_problem(section, field, problem)


def validate_settings[T: BaseModel](section: str, model: type[T], raw: JsonValue) -> T:
    try:
        return model.model_validate({} if raw is None else raw)
    except ValidationError as error:
        raise config_invalid_from(section, error) from error


def _check_schema_version(document: dict[str, JsonValue]) -> None:
    version = document.get("schema_version", RUNTIME_SCHEMA_VERSION)
    if version != RUNTIME_SCHEMA_VERSION:
        raise ConfigInvalid.for_problem(
            RUNTIME_CONFIG_LABEL,
            "schema_version",
            f'must be "{RUNTIME_SCHEMA_VERSION}", got {version!r}',
        )


def _find_section(document: dict[str, JsonValue], parts: tuple[str, ...]) -> JsonValue:
    node: JsonValue = document
    walked: list[str] = [RUNTIME_CONFIG_LABEL]
    for part in parts:
        if node is None:
            return None
        if not isinstance(node, dict):
            raise ConfigInvalid.for_problem(
                ".".join(walked), part, "is inside a value that is not a group of settings"
            )
        node = node.get(part)
        walked.append(part)
    return node


def read_runtime_section[T: BaseModel](paths: PortablePaths, name: str, model: type[T]) -> T:
    parts = split_section_name(name)
    document = load_yaml_mapping(paths.runtime_config_file, RUNTIME_CONFIG_LABEL) or {}
    _check_schema_version(document)
    return validate_settings(name, model, _find_section(document, parts))


def read_config_model[T: BaseModel](config_file: Path, model: type[T]) -> T | None:
    document = load_yaml_mapping(config_file, config_file.stem)
    if document is None:
        return None
    return validate_settings(config_file.stem, model, document)
