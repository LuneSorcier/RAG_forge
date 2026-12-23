from m02_runtime.api import RunLogger
from m03_llm_gateway.contracts import LlmSettings
from m03_llm_gateway.transport import BackoffPolicy, RetryDelay

MODULE_ID: str = "M03"


class GatewayEventLog:
    def __init__(self, logger: RunLogger, safe_base_url: str, settings: LlmSettings) -> None:
        self._logger = logger
        self._safe_base_url = safe_base_url
        self._settings = settings

    def ping_failed(self, error_kind: str, status_code: int | None, detail: str | None) -> None:
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "llm_ping_failed",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "error_kind": error_kind,
                "status_code": status_code,
                "error_detail": detail,
            },
        )

    def ping_result(self, *, reachable: bool) -> None:
        self._logger.event(
            MODULE_ID,
            "INFO" if reachable else "WARNING",
            "llm_ping",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "reachable": reachable,
            },
        )

    def completion_ok(self, attempts: int, model: str, response_model_name: str) -> None:
        self._logger.event(
            MODULE_ID,
            "INFO",
            "llm_completion_ok",
            {
                "model": model,
                "attempts_used": attempts,
                "response_model": response_model_name,
            },
        )

    def invalid_attempt(self, attempt: int, summary: str) -> None:
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "llm_invalid_output_attempt",
            {
                "model": self._settings.model,
                "attempt": attempt,
                "max_attempts": self._settings.max_attempts,
                "error_summary": summary,
            },
        )

    def invalid_exhausted(self, attempts_used: int) -> None:
        self._logger.event(
            MODULE_ID,
            "ERROR",
            "llm_invalid_output",
            {"model": self._settings.model, "attempts_used": attempts_used},
        )

    def unavailable(
        self, error_kind: str, status_code: int | None, detail: str | None = None
    ) -> None:
        self._logger.event(
            MODULE_ID,
            "ERROR",
            "llm_unavailable",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "error_kind": error_kind,
                "status_code": status_code,
                "error_detail": detail,
            },
        )

    def transient_retry(
        self,
        status_code: int,
        retry_attempt: int,
        delay: RetryDelay,
        policy: BackoffPolicy,
    ) -> None:
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "llm_transient_retry",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "status_code": status_code,
                "retry_attempt": retry_attempt,
                "max_retries": policy.max_retries,
                "backoff_seconds": round(delay.seconds, 4),
                "delay_source": delay.source,
                "retry_after_honored": delay.source == "retry_after",
            },
        )

    def pacing_wait(self, wait_seconds: float, min_interval: float) -> None:
        self._logger.event(
            MODULE_ID,
            "INFO",
            "llm_request_pacing_wait",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "wait_seconds": round(wait_seconds, 4),
                "min_request_interval_seconds": min_interval,
            },
        )
