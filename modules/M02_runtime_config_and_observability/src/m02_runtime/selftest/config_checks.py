from pathlib import Path

from pydantic import BaseModel, SecretStr

from m02_runtime.context import RuntimeContext
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m02_runtime.selftest.report import SelfTestCheck
from m02_runtime.session import open_runtime, write_secret

REFUSAL_SENTENCE: str = (
    "A settings file with a wrong value is refused with a message naming the setting "
    "and the problem"
)
SECRET_SENTENCE: str = "A saved key is written to config/secrets.env and read back unchanged"
BAD_SETTINGS_YAML: str = 'schema_version: "2.0"\nllm:\n  timeout_seconds: "soon"\n'
SAVED_KEY_NAME: str = "RAG_FORGE_SELFTEST_SAVED_KEY"
SAVED_KEY_VALUE: str = "sk-TEST-SAVED-456=x"
EXISTING_KEY_NAME: str = "RAG_FORGE_LLM_API_KEY"


class ProbeLlmSettings(BaseModel, frozen=True, extra="forbid"):
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = "qwen2.5:14b"
    api_key_secret: str = "RAG_FORGE_LLM_API_KEY"
    timeout_seconds: int = 120
    max_attempts: int = 3


def _refusal_message(case_root: Path) -> str:
    request = RuntimeOpenRequest(repo_root=case_root, process_kind="selftest")
    with open_runtime(request) as case_context:
        try:
            case_context.section("llm", ProbeLlmSettings)
        except ConfigInvalid as refusal:
            return refusal.message
    return "accepted"


def check_wrong_setting_refused(context: RuntimeContext, work_dir: Path) -> SelfTestCheck:
    good = context.section("llm", ProbeLlmSettings)
    case_root = work_dir / "bad_settings"
    (case_root / "config").mkdir(parents=True, exist_ok=True)
    (case_root / "config" / "runtime_config.yaml").write_text(BAD_SETTINGS_YAML, encoding="utf-8")
    message = _refusal_message(case_root)
    names_problem = message.startswith("llm.timeout_seconds ") and "integer" in message
    context.logger.event("M02", "INFO", "settings_refused", {"message": message})
    return SelfTestCheck(
        sentence=REFUSAL_SENTENCE,
        passed=good.timeout_seconds == ProbeLlmSettings().timeout_seconds and names_problem,
        expected="good file read; wrong file refused with llm.timeout_seconds <problem>",
        actual=f"good timeout={good.timeout_seconds}; refusal: {message}",
    )


def check_secret_round_trip(context: RuntimeContext) -> SelfTestCheck:
    existing_before = context.secret(EXISTING_KEY_NAME)
    write_secret(context, SAVED_KEY_NAME, SecretStr(SAVED_KEY_VALUE))
    file_lines = context.paths.secrets_file.read_text(encoding="utf-8").splitlines()
    in_file = f"{SAVED_KEY_NAME}={SAVED_KEY_VALUE}" in file_lines
    read_back = context.secret(SAVED_KEY_NAME)
    unchanged = read_back is not None and read_back.get_secret_value() == SAVED_KEY_VALUE
    existing_after = context.secret(EXISTING_KEY_NAME)
    kept = existing_before is not None and existing_before == existing_after
    return SelfTestCheck(
        sentence=SECRET_SENTENCE,
        passed=in_file and unchanged and kept,
        expected="in_file=True, read_back_unchanged=True, other_keys_kept=True",
        actual=f"in_file={in_file}, read_back_unchanged={unchanged}, other_keys_kept={kept}",
    )
