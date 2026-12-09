import re
from pathlib import Path

from m02_runtime.contracts import ConfigInvalid
from m02_runtime.files import read_utf8_text, write_text_atomically

SECRET_NAME_SHAPE: re.Pattern[str] = re.compile(r"^[A-Z][A-Z0-9_]*$")
SECRETS_SECTION: str = "secrets"


def read_secret_values(secrets_file: Path) -> dict[str, str]:
    if not secrets_file.is_file():
        return {}
    values: dict[str, str] = {}
    for line in read_utf8_text(secrets_file, SECRETS_SECTION).splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip():
            values[name.strip()] = value.strip()
    return values


def _validate_secret(name: str, value: str) -> None:
    if SECRET_NAME_SHAPE.fullmatch(name) is None:
        raise ConfigInvalid.for_problem(
            SECRETS_SECTION, name, "must use only capital letters, digits and _"
        )
    if value != value.strip() or (bool(value) and value.splitlines() != [value]):
        raise ConfigInvalid.for_problem(
            SECRETS_SECTION, name, "must not contain line breaks or surrounding spaces"
        )


def _replace_or_append(lines: list[str], name: str, value: str) -> list[str]:
    new_line = f"{name}={value}"
    updated: list[str] = []
    replaced = False
    for line in lines:
        if line.partition("=")[0].strip() == name:
            if not replaced:
                updated.append(new_line)
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(new_line)
    return updated


def write_secret_value(secrets_file: Path, name: str, value: str) -> None:
    _validate_secret(name, value)
    existing = (
        read_utf8_text(secrets_file, SECRETS_SECTION).splitlines() if secrets_file.is_file() else []
    )
    lines = _replace_or_append([line for line in existing if line.strip()], name, value)
    write_text_atomically(secrets_file, "\n".join(lines) + "\n")
