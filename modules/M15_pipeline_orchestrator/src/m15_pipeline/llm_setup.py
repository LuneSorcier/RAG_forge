from types import MappingProxyType

from pydantic import SecretStr, ValidationError

from m02_runtime.api import RuntimeContext, write_secret, write_section
from m03_llm_gateway.api import build_gateway
from m03_llm_gateway.contracts import LlmSettings
from m15_pipeline.contracts import MODULE_ID, ConfigureLlmCommand, LlmPreset, SetupResult

PRESET_BASE_URLS: MappingProxyType[LlmPreset, str | None] = MappingProxyType(
    {
        "ollama_local": "http://127.0.0.1:11434/v1",
        "openai": "https://api.openai.com/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "openrouter": "https://openrouter.ai/api/v1",
        "custom": None,
    }
)
OLLAMA_DEFAULT_MODEL: str = "qwen2.5:14b"


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _wanted_settings(current: LlmSettings, command: ConfigureLlmCommand) -> LlmSettings | None:
    base_url = PRESET_BASE_URLS[command.preset]
    if command.preset == "custom":
        base_url = _clean(command.base_url)
    model = _clean(command.model)
    if model is None and command.preset == "ollama_local":
        model = OLLAMA_DEFAULT_MODEL
    if base_url is None or model is None:
        return None
    try:
        return LlmSettings.model_validate(
            {**current.model_dump(), "base_url": base_url, "model": model}
        )
    except ValidationError:
        return None


def configure_llm(context: RuntimeContext, command: ConfigureLlmCommand) -> SetupResult:
    current = context.section("llm", LlmSettings)
    wanted = _wanted_settings(current, command)
    if wanted is None:
        context.logger.event(MODULE_ID, "WARNING", "llm_setup_refused", {"preset": command.preset})
        return SetupResult(saved=False, ai_service_reachable=False)
    raw_key = "" if command.api_key is None else command.api_key.get_secret_value().strip()
    if "\n" in raw_key or "\r" in raw_key:
        context.logger.event(MODULE_ID, "WARNING", "llm_setup_refused", {"preset": command.preset})
        return SetupResult(saved=False, ai_service_reachable=False)
    write_section(context, "llm", wanted)
    if raw_key:
        write_secret(context, wanted.api_key_secret, SecretStr(raw_key))
    reachable = build_gateway(context).ping()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "llm_setup_saved",
        {"preset": command.preset, "model": wanted.model, "reachable": reachable},
    )
    return SetupResult(saved=True, ai_service_reachable=reachable)
