import secrets
from pathlib import Path


def write_text_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    temporary.replace(target)
