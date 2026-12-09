from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import BaseModel, Field, SecretStr

from m02_runtime.api import RuntimeContext, open_runtime, write_secret, write_section
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest


class LlmProbe(BaseModel, frozen=True, extra="forbid"):
    model: str = "qwen2.5:14b"
    timeout_seconds: int = 120
    api_key_secret: str = "RAG_FORGE_LLM_API_KEY"


class WebProbe(BaseModel, frozen=True, extra="forbid"):
    backends: tuple[str, ...] = ("tavily", "ddgs")
    searxng_url: str = ""


class PortProbe(BaseModel, frozen=True, extra="forbid"):
    port: int = Field(default=8765, gt=0)


class ExtendedProbe(BaseModel, frozen=True, extra="forbid"):
    enabled: bool = False
    mirrors_file: str = "config/extended_sources_mirrors.txt"


@pytest.fixture
def app_root(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    (root / "config").mkdir(parents=True)
    return root


@pytest.fixture
def context(app_root: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="cli")) as opened:
        yield opened


def _write_config(app_root: Path, name: str, text: str) -> Path:
    target = app_root / "config" / name
    target.write_text(text, encoding="utf-8")
    return target


def test_missing_file_section_or_key_uses_defaults(context: RuntimeContext) -> None:
    assert context.section("llm", LlmProbe) == LlmProbe()
    _write_config(context.paths.repo_root, "runtime_config.yaml", 'llm:\n  model: "small"\n')
    assert context.section("llm", LlmProbe) == LlmProbe(model="small")
    assert context.section("providers.web", WebProbe) == WebProbe()


def test_dotted_section_names_are_nested_keys(context: RuntimeContext) -> None:
    _write_config(
        context.paths.repo_root,
        "runtime_config.yaml",
        'schema_version: "2.0"\nproviders:\n  web:\n    backends: ["ddgs"]\n',
    )
    assert context.section("providers.web", WebProbe).backends == ("ddgs",)


def test_wrong_value_names_the_setting_and_the_problem(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "runtime_config.yaml", "llm:\n  timeout_seconds: soon\n")
    with pytest.raises(ConfigInvalid) as refusal:
        context.section("llm", LlmProbe)
    assert refusal.value.section == "llm"
    assert refusal.value.field == "timeout_seconds"
    assert refusal.value.message.startswith("llm.timeout_seconds input should be a valid integer")
    assert "'soon'" in str(refusal.value)


def test_unknown_key_is_refused(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "runtime_config.yaml", "web_ui:\n  prot: 1\n")
    with pytest.raises(ConfigInvalid, match=r"^web_ui\.prot extra inputs are not permitted"):
        context.section("web_ui", PortProbe)


def test_wrong_schema_version_is_refused(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "runtime_config.yaml", 'schema_version: "1.0"\n')
    with pytest.raises(ConfigInvalid, match=r'^runtime_config\.schema_version must be "2\.0"'):
        context.section("llm", LlmProbe)


def test_broken_yaml_is_refused_with_its_line(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "runtime_config.yaml", "llm:\n  model: [unclosed\n")
    with pytest.raises(ConfigInvalid, match=r"^runtime_config\.yaml is not valid YAML near line"):
        context.section("llm", LlmProbe)


def test_write_section_rewrites_only_that_section(context: RuntimeContext) -> None:
    config_file = _write_config(
        context.paths.repo_root,
        "runtime_config.yaml",
        'schema_version: "2.0"\nllm:\n  model: "keep-me"\nweb_ui:\n  port: 1\n',
    )
    write_section(context, "web_ui", PortProbe(port=9000))
    write_section(context, "providers.web", WebProbe(backends=("exa",)))
    assert context.section("web_ui", PortProbe).port == 9000
    assert context.section("llm", LlmProbe).model == "keep-me"
    assert context.section("providers.web", WebProbe).backends == ("exa",)
    text = config_file.read_text(encoding="utf-8")
    assert text.index("llm:") < text.index("web_ui:") < text.index("providers:")
    assert not list(config_file.parent.glob("*.tmp"))


def test_write_section_creates_the_file_with_schema_version(context: RuntimeContext) -> None:
    write_section(context, "web_ui", PortProbe(port=9100))
    text = context.paths.runtime_config_file.read_text(encoding="utf-8")
    assert text.startswith("schema_version:")
    assert context.section("web_ui", PortProbe).port == 9100


def test_bad_section_name_is_refused(context: RuntimeContext) -> None:
    with pytest.raises(ConfigInvalid, match="not a valid section name"):
        write_section(context, "Web UI", PortProbe())


def test_secret_is_none_when_missing_or_empty(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "secrets.env", "RAG_FORGE_EXA_API_KEY=\n")
    assert context.secret("RAG_FORGE_EXA_API_KEY") is None
    assert context.secret("RAG_FORGE_TAVILY_API_KEY") is None


def test_saved_secret_reads_back_unchanged_and_keeps_others(context: RuntimeContext) -> None:
    _write_config(context.paths.repo_root, "secrets.env", "RAG_FORGE_LLM_API_KEY=sk-TEST-1\n")
    write_secret(context, "RAG_FORGE_EXA_API_KEY", SecretStr("exa=value#1"))
    write_secret(context, "RAG_FORGE_LLM_API_KEY", SecretStr("sk-TEST-2"))
    lines = context.paths.secrets_file.read_text(encoding="utf-8").splitlines()
    assert lines == ["RAG_FORGE_LLM_API_KEY=sk-TEST-2", "RAG_FORGE_EXA_API_KEY=exa=value#1"]
    exa_key = context.secret("RAG_FORGE_EXA_API_KEY")
    assert exa_key is not None
    assert exa_key.get_secret_value() == "exa=value#1"
    log_text = context.logger.log_file.read_text(encoding="utf-8")
    assert "exa=value#1" not in log_text
    assert "sk-TEST" not in log_text


@pytest.mark.parametrize(
    ("name", "value"),
    [("lower_case", "x"), ("RAG_KEY", "two\nlines"), ("RAG_KEY", " padded ")],
)
def test_unsafe_secret_is_refused(context: RuntimeContext, name: str, value: str) -> None:
    with pytest.raises(ConfigInvalid, match=r"^secrets\."):
        write_secret(context, name, SecretStr(value))
    assert not context.paths.secrets_file.exists()


def test_config_files_read_as_model_mapping_or_text(context: RuntimeContext) -> None:
    root = context.paths.repo_root
    _write_config(root, "extended_sources_config.yaml", "enabled: true\nwhen: 2026-01-02\n")
    _write_config(root, "extended_sources_mirrors.txt", "https://mirror.example\n")
    mapping = context.read_config_mapping(context.paths.extended_sources_config_file)
    assert mapping == {"enabled": True, "when": "2026-01-02"}
    mirrors = context.read_config_text(Path("config/extended_sources_mirrors.txt"))
    assert mirrors == "https://mirror.example\n"
    with pytest.raises(ConfigInvalid, match=r"^extended_sources_config\.when extra inputs"):
        context.read_config_file(context.paths.extended_sources_config_file, ExtendedProbe)


def test_absent_config_files_read_as_none(context: RuntimeContext) -> None:
    assert context.read_config_file(context.paths.selectors_local_file, ExtendedProbe) is None
    assert context.read_config_mapping(context.paths.selectors_manifest_file) is None
    assert context.read_config_text(context.paths.extended_sources_mirrors_file) is None


def test_files_outside_config_or_not_yaml_are_refused(context: RuntimeContext) -> None:
    outside = context.paths.repo_root / "pyproject.toml"
    with pytest.raises(ConfigInvalid, match="inside the config folder"):
        context.read_config_text(outside)
    with pytest.raises(ConfigInvalid, match="inside the config folder"):
        context.read_config_mapping(Path("config/../secrets.yaml"))
    with pytest.raises(ConfigInvalid, match="must be a YAML file"):
        context.read_config_mapping(context.paths.extended_sources_mirrors_file)
