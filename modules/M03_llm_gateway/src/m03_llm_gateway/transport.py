import math
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal
from urllib.parse import urlsplit

from openai import APIStatusError, OpenAI, Timeout
from openai.types.chat import ChatCompletionMessageParam
from pydantic import SecretStr

from m02_runtime.api import CancelToken, RunLogger
from m02_runtime.contracts import Clock
from m03_llm_gateway.contracts import LlmSettings
from m03_llm_gateway.structured import PromptMessage

type SleepFn = Callable[[float], None]
type RandomUnitFn = Callable[[], float]
type RetryDelaySource = Literal["retry_after", "exponential_backoff"]

LOCAL_NO_AUTH_PLACEHOLDER: str = "ollama"
CONNECT_TIMEOUT_SECONDS: float = 4.0
PING_TIMEOUT_SECONDS: float = 4.0
MAX_ERROR_DETAIL_CHARS: int = 200
TRANSIENT_STATUS_CODES: frozenset[int] = frozenset({429, 503})
MAX_TRANSIENT_RETRIES: int = 5
TRANSIENT_BACKOFF_SECONDS: float = 2.0
MAX_RETRY_DELAY_SECONDS: float = 60.0
TRANSIENT_JITTER_RATIO: float = 0.25
JITTER_GRANULARITY: int = 1000
MAX_BACKOFF_EXPONENT: int = 30


@dataclass(frozen=True)
class BackoffPolicy:
    max_retries: int = 5
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 60.0
    jitter_ratio: float = 0.25
    clock: Clock | None = None
    sleep_fn: SleepFn | None = None
    random_unit: RandomUnitFn | None = None


@dataclass(frozen=True)
class RetryDelay:
    seconds: float
    source: RetryDelaySource


@dataclass(frozen=True)
class TransientFailure:
    status_code: int
    retry_after: str | None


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


def error_retry_after(error: Exception) -> str | None:
    if not isinstance(error, APIStatusError):
        return None
    raw_header = error.response.headers.get("retry-after")
    return raw_header if isinstance(raw_header, str) else None


def error_detail(error: Exception, logger: RunLogger) -> str | None:
    if not isinstance(error, APIStatusError):
        return None
    redacted = logger.redact_text(str(error))
    compact = " ".join(redacted.split())
    return compact[:MAX_ERROR_DETAIL_CHARS] if compact else None


def _parse_retry_after_date(
    cleaned: str,
    now_utc: datetime,
    max_delay_seconds: float,
) -> float | None:
    try:
        moment = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError, OverflowError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    delta = (moment - now_utc).total_seconds()
    if not math.isfinite(delta):
        return None
    return min(max(delta, 0.0), max_delay_seconds)


def parse_retry_after_header(
    raw_value: str | None,
    now_utc: datetime,
    max_delay_seconds: float = MAX_RETRY_DELAY_SECONDS,
) -> float | None:
    cleaned = raw_value.strip() if raw_value is not None else ""
    if not cleaned:
        return None
    try:
        numeric = float(cleaned)
    except ValueError:
        return _parse_retry_after_date(cleaned, now_utc, max_delay_seconds)
    if not math.isfinite(numeric):
        return None
    return min(max(numeric, 0.0), max_delay_seconds)


def _default_random_unit() -> float:
    return secrets.randbelow(JITTER_GRANULARITY) / float(JITTER_GRANULARITY)


def compute_retry_delay(
    retry_attempt: int,
    retry_after_raw: str | None,
    policy: BackoffPolicy,
    now_utc: datetime,
) -> RetryDelay:
    header_seconds = parse_retry_after_header(retry_after_raw, now_utc, policy.max_delay_seconds)
    if header_seconds is not None:
        return RetryDelay(seconds=header_seconds, source="retry_after")
    exponent = min(max(retry_attempt - 1, 0), MAX_BACKOFF_EXPONENT)
    base_delay = policy.base_delay_seconds * (2.0**exponent)
    unit_fn = policy.random_unit or _default_random_unit
    unit = min(max(unit_fn(), 0.0), 1.0)
    jittered = base_delay + (base_delay * policy.jitter_ratio * unit)
    capped = min(max(jittered, 0.0), policy.max_delay_seconds)
    return RetryDelay(seconds=capped, source="exponential_backoff")


def pacing_wait_seconds(
    min_interval: float,
    last_request_at: float | None,
    now_monotonic: float,
) -> float:
    if min_interval <= 0.0 or last_request_at is None:
        return 0.0
    remaining = min_interval - (now_monotonic - last_request_at)
    return remaining if remaining > 0.0 else 0.0


def sleep_with_policy(
    seconds: float,
    policy: BackoffPolicy,
    clock: Clock,
    cancel: CancelToken | None,
) -> None:
    if cancel is not None:
        cancel.raise_if_cancelled()
    if policy.sleep_fn is not None:
        policy.sleep_fn(seconds)
    else:
        clock.sleep(seconds)
    if cancel is not None:
        cancel.raise_if_cancelled()
