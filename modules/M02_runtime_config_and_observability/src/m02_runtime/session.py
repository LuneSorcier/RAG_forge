from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager

from pydantic import BaseModel, SecretStr

from m02_runtime.clocks import CancelToken, SystemClock
from m02_runtime.context import MODULE_ID, RuntimeContext
from m02_runtime.contracts import RUNTIME_SCHEMA_VERSION, RuntimeOpenRequest
from m02_runtime.paths import AppFolderMissingError, build_portable_paths
from m02_runtime.run_logger import open_run_logger
from m02_runtime.secrets_store import read_secret_values, write_secret_value
from m02_runtime.yaml_io import split_section_name, to_json_value, write_yaml_section


@contextmanager
def _runtime_session(request: RuntimeOpenRequest) -> Iterator[RuntimeContext]:
    if not request.repo_root.is_dir():
        raise AppFolderMissingError.for_root(request.repo_root)
    paths = build_portable_paths(request.repo_root, request.cache_root)
    clock = SystemClock()
    logger = open_run_logger(
        paths.app_runtime_logs_dir,
        request.process_kind,
        clock,
        read_secret_values(paths.secrets_file).values(),
    )
    context = RuntimeContext(
        run_id=logger.run_id,
        job_id=None,
        paths=paths,
        logger=logger,
        cancel=CancelToken(),
        clock=clock,
    )
    logger.event(
        MODULE_ID,
        "INFO",
        "runtime_opened",
        {"process": request.process_kind, "repo_root": paths.repo_root.as_posix()},
    )
    try:
        yield context
    finally:
        logger.event(
            MODULE_ID, "INFO", "runtime_closed", {"cancelled": context.cancel.is_cancelled()}
        )
        logger.close()


def open_runtime(request: RuntimeOpenRequest) -> AbstractContextManager[RuntimeContext]:
    return _runtime_session(request)


def write_section(context: RuntimeContext, name: str, value: BaseModel) -> None:
    parts = split_section_name(name)
    dumped = to_json_value(value.model_dump(mode="json"))
    section_value = dumped if isinstance(dumped, dict) else {}
    write_yaml_section(
        context.paths.runtime_config_file, parts, section_value, RUNTIME_SCHEMA_VERSION
    )
    context.logger.event(
        MODULE_ID, "INFO", "section_written", {"section": name, "keys": len(section_value)}
    )


def write_secret(context: RuntimeContext, name: str, value: SecretStr) -> None:
    plain_value = value.get_secret_value()
    context.logger.redact_value(plain_value)
    write_secret_value(context.paths.secrets_file, name, plain_value)
    context.logger.event(MODULE_ID, "INFO", "secret_saved", {"name": name})
