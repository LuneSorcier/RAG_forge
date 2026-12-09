import io
import re
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError

from m02_runtime.contracts import ConfigInvalid, JsonValue
from m02_runtime.files import read_utf8_text, write_text_atomically

SECTION_PART_SHAPE: re.Pattern[str] = re.compile(r"^[a-z][a-z0-9_]*$")


def to_json_value(raw: object) -> JsonValue:
    if raw is None or isinstance(raw, (str, bool, int, float)):
        return raw
    if isinstance(raw, dict):
        return {str(key): to_json_value(value) for key, value in raw.items()}
    if isinstance(raw, (list, tuple)):
        return [to_json_value(item) for item in raw]
    return str(raw)


def _yaml_problem(error: YAMLError) -> str:
    mark = getattr(error, "problem_mark", None)
    line_number = getattr(mark, "line", None)
    where = f" near line {line_number + 1}" if isinstance(line_number, int) else ""
    return f"is not valid YAML{where}"


def load_yaml_mapping(path: Path, label: str) -> dict[str, JsonValue] | None:
    if not path.is_file():
        return None
    text = read_utf8_text(path, label)
    try:
        raw = YAML(typ="safe", pure=True).load(text)
    except YAMLError as error:
        raise ConfigInvalid.for_problem(label, "yaml", _yaml_problem(error)) from error
    converted = to_json_value(raw)
    if converted is None:
        return {}
    if not isinstance(converted, dict):
        raise ConfigInvalid.for_problem(label, "yaml", "must hold named settings at the top level")
    return converted


def split_section_name(name: str) -> tuple[str, ...]:
    parts = tuple(name.split("."))
    if not all(SECTION_PART_SHAPE.fullmatch(part) for part in parts):
        raise ConfigInvalid.for_problem(
            "runtime_config", name, "is not a valid section name (use lower_case.parts)"
        )
    if parts[0] == "schema_version":
        raise ConfigInvalid.for_problem(
            "runtime_config", name, "is reserved for the file schema version"
        )
    return parts


def _load_round_trip(path: Path, yaml: YAML) -> CommentedMap:
    if not path.is_file():
        return CommentedMap()
    try:
        document = yaml.load(read_utf8_text(path, path.stem))
    except YAMLError as error:
        raise ConfigInvalid.for_problem(path.stem, "yaml", _yaml_problem(error)) from error
    if document is None:
        return CommentedMap()
    if not isinstance(document, CommentedMap):
        raise ConfigInvalid.for_problem(
            path.stem, "yaml", "must hold named settings at the top level"
        )
    return document


def _parent_mapping(document: CommentedMap, parts: tuple[str, ...], label: str) -> CommentedMap:
    node = document
    for depth, part in enumerate(parts[:-1]):
        child = node.get(part)
        if child is None:
            child = CommentedMap()
            node[part] = child
        elif not isinstance(child, CommentedMap):
            dotted = ".".join(parts[: depth + 1])
            raise ConfigInvalid.for_problem(label, dotted, "must hold named settings")
        node = child
    return node


def write_yaml_section(
    path: Path,
    parts: tuple[str, ...],
    value: dict[str, JsonValue],
    schema_version: str,
) -> None:
    yaml = YAML(typ="rt", pure=True)
    yaml.default_flow_style = False
    document = _load_round_trip(path, yaml)
    if "schema_version" not in document:
        document.insert(0, "schema_version", schema_version)
    elif document["schema_version"] != schema_version:
        found = document["schema_version"]
        raise ConfigInvalid.for_problem(
            path.stem, "schema_version", f'must be "{schema_version}", got {found!r}'
        )
    _parent_mapping(document, parts, path.stem)[parts[-1]] = value
    buffer = io.StringIO()
    yaml.dump(document, buffer)
    write_text_atomically(path, buffer.getvalue())
