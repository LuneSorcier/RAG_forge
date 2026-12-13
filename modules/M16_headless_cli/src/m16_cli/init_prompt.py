from types import MappingProxyType

from pydantic import SecretStr

from m02_runtime.api import RunLogger
from m15_pipeline.contracts import ConfigureLlmCommand, LlmPreset
from m16_cli.contracts import CliTerminal, CliUsageError

PRESET_MAP: MappingProxyType[str, LlmPreset] = MappingProxyType(
    {
        "ollama_local": "ollama_local",
        "openai": "openai",
        "gemini": "gemini",
        "openrouter": "openrouter",
        "custom": "custom",
    }
)
DEFAULT_OLLAMA_MODEL: str = "qwen2.5:14b"
PRESET_PROMPT_TEXT: str = (
    "AI preset (ollama_local, openai, gemini, openrouter, custom) [ollama_local]: "
)
BASE_URL_PROMPT_TEXT: str = "Base URL: "
KEY_PROMPT_TEXT: str = "API key (leave blank if not needed): "


def _model_prompt(preset: LlmPreset) -> str:
    if preset == "ollama_local":
        return f"Model [{DEFAULT_OLLAMA_MODEL}]: "
    return "Model: "


def collect_init_command(terminal: CliTerminal, logger: RunLogger) -> ConfigureLlmCommand:
    raw_preset = terminal.read_line(PRESET_PROMPT_TEXT).strip() or "ollama_local"
    if raw_preset not in PRESET_MAP:
        raise CliUsageError.invalid_preset()
    preset = PRESET_MAP[raw_preset]
    base_url: str | None = None
    if preset == "custom":
        base_url = terminal.read_line(BASE_URL_PROMPT_TEXT).strip()
        if not base_url:
            raise CliUsageError.missing_field("base_url")
    raw_model = terminal.read_line(_model_prompt(preset)).strip()
    model = raw_model or (DEFAULT_OLLAMA_MODEL if preset == "ollama_local" else "")
    if not model:
        raise CliUsageError.missing_field("model")
    raw_key = terminal.read_secret(KEY_PROMPT_TEXT).strip()
    if raw_key:
        logger.redact_value(raw_key)
    api_key = SecretStr(raw_key) if raw_key else None
    return ConfigureLlmCommand(preset=preset, base_url=base_url, model=model, api_key=api_key)
