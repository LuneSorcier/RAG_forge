from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from m02_runtime.api import (
    FakeClock,
    RuntimeContext,
    SystemClock,
    open_runtime,
    slugify,
    write_secret,
    write_section,
)
from m02_runtime.contracts import Cancelled, ConfigInvalid, RuntimeOpenRequest
from m02_runtime.files import write_text_atomically

INVALID_UTF8: bytes = b"KEY=\xff\xfe\n"


class PortProbe(BaseModel, frozen=True, extra="forbid"):
    port: int = 8765


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    root = tmp_path / "app"
    (root / "config").mkdir(parents=True)
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="cli")) as opened:
        yield opened


def test_schema_version_is_not_a_writable_section(context: RuntimeContext) -> None:
    with pytest.raises(ConfigInvalid, match="reserved for the file schema version"):
        write_section(context, "schema_version", PortProbe())
    assert not context.paths.runtime_config_file.exists()


def test_write_section_refuses_a_file_with_another_schema_version(
    context: RuntimeContext,
) -> None:
    config_file = context.paths.runtime_config_file
    config_file.write_text('schema_version: "1.0"\n', encoding="utf-8")
    with pytest.raises(ConfigInvalid, match=r'schema_version must be "2\.0", got \'1\.0\''):
        write_section(context, "web_ui", PortProbe())
    assert config_file.read_text(encoding="utf-8") == 'schema_version: "1.0"\n'


def test_write_section_refuses_to_replace_a_plain_value_parent(context: RuntimeContext) -> None:
    config_file = context.paths.runtime_config_file
    config_file.write_text('schema_version: "2.0"\nproviders: off\n', encoding="utf-8")
    with pytest.raises(ConfigInvalid) as refusal:
        write_section(context, "providers.web", PortProbe())
    assert refusal.value.field == "providers"
    assert "providers: off" in config_file.read_text(encoding="utf-8")


def test_non_utf8_files_are_refused_as_config_errors(context: RuntimeContext) -> None:
    paths = context.paths
    paths.runtime_config_file.write_bytes(INVALID_UTF8)
    paths.secrets_file.write_bytes(INVALID_UTF8)
    paths.extended_sources_mirrors_file.write_bytes(INVALID_UTF8)
    paths.extended_sources_config_file.write_bytes(INVALID_UTF8)
    encoding_problem = r"\.encoding must be valid UTF-8$"
    with pytest.raises(ConfigInvalid, match=encoding_problem):
        context.section("web_ui", PortProbe)
    with pytest.raises(ConfigInvalid, match=encoding_problem):
        write_section(context, "web_ui", PortProbe())
    with pytest.raises(ConfigInvalid, match=r"^secrets\.encoding"):
        context.secret("KEY")
    with pytest.raises(ConfigInvalid, match=r"^secrets\.encoding"):
        write_secret(context, "KEY", SecretStr("value"))
    with pytest.raises(ConfigInvalid, match=encoding_problem):
        context.read_config_text(paths.extended_sources_mirrors_file)
    with pytest.raises(ConfigInvalid, match=encoding_problem):
        context.read_config_mapping(paths.extended_sources_config_file)


@pytest.mark.parametrize("code_point", [0x2028, 0x2029, 0x85, 0x0B, 0x0C, 0x1C])
def test_secret_with_any_line_break_is_refused(context: RuntimeContext, code_point: int) -> None:
    with pytest.raises(ConfigInvalid, match="line breaks"):
        write_secret(context, "RAG_KEY", SecretStr(f"sk-TEST{chr(code_point)}tail"))
    assert not context.paths.secrets_file.exists()


def test_refused_secret_does_not_change_log_redactions(context: RuntimeContext) -> None:
    with pytest.raises(ConfigInvalid):
        write_secret(context, "lower_case", SecretStr("plain-visible-word"))
    context.logger.event("M02", "INFO", "probe", {"value": "plain-visible-word"})
    assert "plain-visible-word" in context.logger.log_file.read_text(encoding="utf-8")


def test_secret_inside_job_id_is_redacted(context: RuntimeContext) -> None:
    write_secret(context, "RAG_KEY", SecretStr("sk-TEST-job"))
    job_context = context.for_job("sk-TEST-job")
    assert job_context.job_id is not None
    assert job_context.job_id.startswith("sk-TEST-job-")
    log_text = context.logger.log_file.read_text(encoding="utf-8")
    assert "sk-TEST" not in log_text
    assert '"job_id": "***-' in log_text


def test_failed_atomic_write_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_replace(_self: Path, _target: Path) -> Path:
        raise PermissionError

    monkeypatch.setattr(Path, "replace", refuse_replace)
    target = tmp_path / "secrets.env"
    with pytest.raises(PermissionError):
        write_text_atomically(target, "RAG_KEY=sk-TEST\n")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("seconds", [-1.0, float("nan"), float("inf"), float("-inf")])
def test_both_clocks_refuse_negative_or_non_finite_sleep(seconds: float) -> None:
    fake = FakeClock()
    with pytest.raises(ValueError, match="negative or non-finite"):
        fake.sleep(seconds)
    with pytest.raises(ValueError, match="negative or non-finite"):
        SystemClock().sleep(seconds)
    assert fake.monotonic() == 0.0


def test_fake_clock_refuses_naive_start_and_normalises_to_utc() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FakeClock(datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None))
    local_start = datetime(2026, 1, 1, 3, tzinfo=timezone(timedelta(hours=3)))
    now = FakeClock(local_start).now_utc()
    assert now == datetime(2026, 1, 1, tzinfo=UTC)
    assert now.tzinfo is UTC


@pytest.mark.parametrize("max_length", [0, -5])
def test_slugify_refuses_a_length_below_one(max_length: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        slugify("hello", max_length=max_length)
    assert slugify("hello", max_length=1) == "h"


def test_cancelled_accepts_an_optional_message() -> None:
    assert str(Cancelled()) == "The run was cancelled"
    assert str(Cancelled("stopped by user")) == "stopped by user"
