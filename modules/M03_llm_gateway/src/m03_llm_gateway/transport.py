from urllib.parse import urlsplit

from openai import APIStatusError, OpenAI, Timeout
from openai.types.chat import ChatCompletionMessageParam
from pydantic import SecretStr

from m02_runtime.api import RunLogger
from m03_llm_gateway.contracts import LlmSettings
from m03_llm_gateway.structured import PromptMessage

LOCAL_NO_AUTH_PLACEHOLDER: str = "ollama"
CONNECT_TIMEOUT_SECONDS: float = 4.0
PING_TIMEOUT_SECONDS: float = 4.0
MAX_ERROR_DETAIL_CHARS: int = 200
TRANSIENT_STATUS_CODES: frozenset[int] = frozenset({429, 503})
MAX_TRANSIENT_RETRIES: int = 2
TRANSIENT_BACKOFF_SECONDS: float = 0.1


def to_openai_message(message: PromptMessage) -> ChatCompletionMessageParam:
    if message.role == "system":
        return {"role": "system", "content": message.content}
    if message.role == "assistant":
        return {"role": "assistant", "content": message.content}
    return {"role": "user", "content": message.content}


def safe_log_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    host = parsed.hostname or ""
    host_part = f"[{host}]" if ":" in host else host
    port_part = f":{parsed.port}" if parsed.port is not None else ""
    if parsed.scheme and host_part:
        return f"{parsed.scheme}://{host_part}{port_part}{parsed.path}"
    return parsed.path


def extract_secret(api_key: SecretStr | None) -> str | None:
    if api_key is None:
        return None
    raw = api_key.get_secret_value().strip()
    return raw if raw else None


def build_openai_client(settings: LlmSettings, raw_secret: str | None) -> OpenAI:
    total_timeout = float(settings.timeout_seconds)
    connect_timeout = min(total_timeout, CONNECT_TIMEOUT_SECONDS)
    credential = raw_secret if raw_secret is not None else LOCAL_NO_AUTH_PLACEHOLDER
    client = OpenAI(
        base_url=settings.base_url,
        api_key=credential,
        timeout=Timeout(total_timeout, connect=connect_timeout),
        max_retries=0,
    )
    client.organization = None
    client.project = None
    return client


def error_status_code(error: Exception) -> int | None:
    if isinstance(error, APIStatusError):
        return error.status_code
    return None


def error_detail(error: Exception, logger: RunLogger) -> str | None:
    if not isinstance(error, APIStatusError):
        return None
    redacted = logger.redact_text(str(error))
    compact = " ".join(redacted.split())
    return compact[:MAX_ERROR_DETAIL_CHARS] if compact else None
