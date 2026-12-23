import hashlib
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from m02_runtime.api import RuntimeContext
from m11_staging_guard.contracts import StagingDeleteFailed
from m15_pipeline.contracts import IMPORT_SUFFIXES, MODULE_ID

COPY_CHUNK_BYTES: int = 1048576
DELETE_ATTEMPTS: int = 20
DELETE_PAUSE_SECONDS: float = 0.1


class LocalImportError(Exception):
    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code

    @classmethod
    def missing(cls, name: str) -> Self:
        return cls("file_missing", f"The file {name!r} could not be found")

    @classmethod
    def not_a_file(cls, name: str) -> Self:
        return cls("not_a_file", f"{name!r} is not a file")

    @classmethod
    def unsupported(cls, name: str) -> Self:
        allowed = ", ".join(IMPORT_SUFFIXES)
        return cls("unsupported_format", f"{name!r} has an unsupported type. Use {allowed}")

    @classmethod
    def empty(cls, name: str) -> Self:
        return cls("file_empty", f"The file {name!r} is empty")

    @classmethod
    def too_large(cls, name: str, max_bytes: int) -> Self:
        return cls("file_too_large", f"The file {name!r} is larger than {max_bytes} bytes")

    @classmethod
    def already_staged(cls, name: str) -> Self:
        return cls("inside_staging", f"{name!r} is inside the staging folder. Move it elsewhere")

    @classmethod
    def unreadable(cls, name: str, detail: str) -> Self:
        return cls("file_unreadable", f"The file {name!r} could not be read: {detail}")

    @classmethod
    def content_mismatch(cls, name: str, detected: str) -> Self:
        message = f"The contents of {name!r} do not match its type: they look like {detected}"
        return cls("content_mismatch", message)

    @classmethod
    def bad_identifier(cls, label: str) -> Self:
        return cls("invalid_identifier", f"The {label} is not valid. Check it for typing errors")


@dataclass(frozen=True)
class LocalFile:
    path: Path
    name: str
    suffix: str


@dataclass(frozen=True)
class StagedCopy:
    path: Path
    sha256_hex: str
    byte_size: int


def _resolved(file_path: Path) -> Path:
    try:
        return file_path.resolve(strict=True)
    except (OSError, ValueError):
        raise LocalImportError.missing(file_path.name) from None


def checked_local_file(context: RuntimeContext, file_path: Path, max_bytes: int) -> LocalFile:
    resolved = _resolved(file_path)
    name, suffix = resolved.name, resolved.suffix.lower()
    if not resolved.is_file():
        raise LocalImportError.not_a_file(name)
    if suffix not in IMPORT_SUFFIXES:
        raise LocalImportError.unsupported(name)
    if resolved.is_relative_to(context.paths.staging_dir.resolve()):
        raise LocalImportError.already_staged(name)
    byte_size = resolved.stat().st_size
    if byte_size == 0:
        raise LocalImportError.empty(name)
    if byte_size > max_bytes:
        raise LocalImportError.too_large(name, max_bytes)
    return LocalFile(path=resolved, name=name, suffix=suffix)


def _copy_bounded(
    context: RuntimeContext, source: LocalFile, target: Path, max_bytes: int
) -> StagedCopy:
    digest = hashlib.sha256()
    byte_size = 0
    try:
        with source.path.open("rb") as reading, target.open("xb") as writing:
            while block := reading.read(COPY_CHUNK_BYTES):
                context.cancel.raise_if_cancelled()
                byte_size += len(block)
                if byte_size > max_bytes:
                    raise LocalImportError.too_large(source.name, max_bytes)
                digest.update(block)
                writing.write(block)
    except OSError as error:
        raise LocalImportError.unreadable(source.name, type(error).__name__) from error
    return StagedCopy(path=target, sha256_hex=digest.hexdigest(), byte_size=byte_size)


def _delete_staged(context: RuntimeContext, target: Path) -> None:
    for _ in range(DELETE_ATTEMPTS):
        try:
            target.unlink(missing_ok=True)
        except OSError:
            context.clock.sleep(DELETE_PAUSE_SECONDS)
        else:
            context.logger.event(MODULE_ID, "INFO", "local_copy_deleted", {"name": target.name})
            return
    context.logger.event(MODULE_ID, "ERROR", "local_copy_delete_failed", {"name": target.name})
    raise StagingDeleteFailed(target)


@contextmanager
def staged_copy(context: RuntimeContext, source: LocalFile, max_bytes: int) -> Iterator[StagedCopy]:
    staging_dir = context.paths.staging_dir
    staging_dir.mkdir(parents=True, exist_ok=True)
    target = staging_dir / f"staged-{secrets.token_hex(8)}{source.suffix}"
    try:
        yield _copy_bounded(context, source, target, max_bytes)
    finally:
        _delete_staged(context, target)
