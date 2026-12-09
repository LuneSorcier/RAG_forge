import dataclasses
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from pydantic import BaseModel, SecretStr

from m02_runtime.clocks import CancelToken
from m02_runtime.contracts import Clock, ConfigInvalid, JsonValue, PortablePaths, RunId
from m02_runtime.files import read_utf8_text
from m02_runtime.paths import resolve_config_path
from m02_runtime.run_logger import RunLogger
from m02_runtime.secrets_store import read_secret_values
from m02_runtime.settings import read_config_model, read_runtime_section
from m02_runtime.yaml_io import load_yaml_mapping

MODULE_ID: str = "M02"
YAML_SUFFIXES: frozenset[str] = frozenset({".yaml", ".yml"})


class JobKindError(ValueError):
    @classmethod
    def empty(cls) -> Self:
        return cls("A job kind must be a non-empty word such as build")


@dataclass(frozen=True)
class RuntimeContext:
    run_id: RunId
    job_id: str | None
    paths: PortablePaths
    logger: RunLogger
    cancel: CancelToken
    clock: Clock

    def section[T: BaseModel](self, name: str, model: type[T]) -> T:
        return read_runtime_section(self.paths, name, model)

    def secret(self, name: str) -> SecretStr | None:
        value = read_secret_values(self.paths.secrets_file).get(name, "")
        if value:
            self.logger.redact_value(value)
        self.logger.event(
            MODULE_ID, "INFO", "secret_lookup", {"name": name, "present": bool(value)}
        )
        return SecretStr(value) if value else None

    def read_config_file[T: BaseModel](self, path: Path, model: type[T]) -> T | None:
        return read_config_model(self._yaml_config_path(path), model)

    def read_config_mapping(self, path: Path) -> dict[str, JsonValue] | None:
        config_file = self._yaml_config_path(path)
        return load_yaml_mapping(config_file, config_file.stem)

    def read_config_text(self, path: Path) -> str | None:
        config_file = resolve_config_path(self.paths, path)
        if not config_file.is_file():
            return None
        return read_utf8_text(config_file, config_file.stem)

    def for_job(self, job_kind: str) -> "RuntimeContext":
        if not job_kind.strip():
            raise JobKindError.empty()
        job_id = f"{job_kind.strip()}-{secrets.token_hex(4)}"
        job_context = dataclasses.replace(
            self,
            job_id=job_id,
            logger=self.logger.for_job(job_id),
            cancel=CancelToken(),
        )
        job_context.logger.event(MODULE_ID, "INFO", "job_started", {"job_kind": job_kind})
        return job_context

    def _yaml_config_path(self, path: Path) -> Path:
        config_file = resolve_config_path(self.paths, path)
        if config_file.suffix.lower() not in YAML_SUFFIXES:
            raise ConfigInvalid.for_problem(
                config_file.stem, "path", "must be a YAML file (.yaml or .yml)"
            )
        return config_file
