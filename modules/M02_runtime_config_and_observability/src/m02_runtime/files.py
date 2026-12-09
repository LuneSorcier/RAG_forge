import secrets
from pathlib import Path

from m02_runtime.contracts import ConfigInvalid


def read_utf8_text(path: Path, label: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ConfigInvalid.for_problem(label, "encoding", "must be valid UTF-8") from error


def write_text_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_bytes(text.encode("utf-8"))
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
