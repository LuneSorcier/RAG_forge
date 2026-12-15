import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import override

from m02_runtime.api import CancelToken, RunLogger
from m02_runtime.contracts import Clock, JsonValue
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestSettings,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
)
from m06_harvest_core.fixture_store import FixtureStore
from m06_harvest_core.wire import OutgoingRequest, RecordedResponse, Wire

MODULE_ID: str = "M06"
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 503})
LOWEST_SUCCESS_STATUS: int = 200
LOWEST_REDIRECT_STATUS: int = 300


def build_user_agent(contact_email: str) -> str:
    email = contact_email.strip()
    if email:
        return f"RAG-Forge/1.0 (contact: {email})"
    return "RAG-Forge/1.0 (local research tool)"


@dataclass(frozen=True)
class ClientParts:
    settings: HarvestSettings
    mode: FixtureMode
    clock: Clock
    wire: Wire
    logger: RunLogger
    cancel: CancelToken | None = None


class PoliteClient(PoliteHttpClient):
    def __init__(self, parts: ClientParts) -> None:
        self._parts = parts
        self._settings = parts.settings
        self._last_request_by_host: dict[str, float] = {}
        directory = parts.mode.directory
        self._store = None if directory is None else FixtureStore(directory)

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        return self._decoded(self.get_text(url, params, headers, secret_params), url)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        request = OutgoingRequest(
            method="GET",
            url=url,
            params=dict(params),
            secret_params=dict(secret_params or {}),
            headers=dict(headers or {}),
        )
        return self._exchange(request).body

    @override
    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        request = OutgoingRequest(
            method="POST", url=url, headers=dict(headers or {}), json_body=dict(body)
        )
        return self._decoded(self._exchange(request).body, url)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        request = OutgoingRequest(
            method="POST", url=url, headers=dict(headers or {}), form=dict(form)
        )
        return self._decoded(self._exchange(request).body, url)

    def _decoded(self, body: str, url: str) -> JsonValue:
        try:
            decoded: JsonValue = json.loads(body)
        except ValueError as error:
            message = f"The answer from {url} is not valid JSON"
            raise ProviderResponseInvalid(message) from error
        return decoded

    def _exchange(self, request: OutgoingRequest) -> RecordedResponse:
        for value in request.secret_params.values():
            if value:
                self._parts.logger.redact_value(value)
        mode = self._parts.mode.kind
        if mode == "live":
            return self._checked(request, self._send_with_retries(request))
        store = self._require_store()
        if mode == "replay":
            response = store.read(request)
            self._log("fixture_replayed", request, response.status)
            return self._checked(request, response)
        checked = self._checked(request, self._send_with_retries(request))
        store.write(request, checked)
        self._log("fixture_recorded", request, checked.status)
        return checked

    def _raise_if_cancelled(self) -> None:
        if self._parts.cancel is not None:
            self._parts.cancel.raise_if_cancelled()

    def _require_store(self) -> FixtureStore:
        if self._store is None:
            message = f"Fixture mode {self._parts.mode.kind} needs a fixture directory"
            raise ProviderResponseInvalid(message)
        return self._store

    def _checked(self, request: OutgoingRequest, response: RecordedResponse) -> RecordedResponse:
        if response.status in RETRYABLE_STATUS_CODES:
            retries = self._settings.max_retries
            message = f"{request.url} still answered {response.status} after {retries} retries"
            raise ProviderRateLimited(message)
        if not LOWEST_SUCCESS_STATUS <= response.status < LOWEST_REDIRECT_STATUS:
            raise ProviderHttpError(response.status, request.url)
        return response

    def _send_with_retries(self, request: OutgoingRequest) -> RecordedResponse:
        response = self._send_spaced(request)
        retries_done = 0
        while (
            response.status in RETRYABLE_STATUS_CODES and retries_done < self._settings.max_retries
        ):
            wait_seconds = self._retry_wait_seconds(response, retries_done)
            self._parts.logger.event(
                MODULE_ID,
                "WARNING",
                "http_retry_wait",
                {"host": request.host, "status": response.status, "wait_seconds": wait_seconds},
            )
            self._raise_if_cancelled()
            self._parts.clock.sleep(wait_seconds)
            retries_done += 1
            response = self._send_spaced(request)
        return response

    def _send_spaced(self, request: OutgoingRequest) -> RecordedResponse:
        self._raise_if_cancelled()
        self._wait_for_host(request.host)
        self._raise_if_cancelled()
        response = self._parts.wire.send(request)
        self._log("http_request", request, response.status)
        return response

    def _wait_for_host(self, host: str) -> None:
        interval = self._settings.per_host_min_interval_seconds
        clock = self._parts.clock
        last_request = self._last_request_by_host.get(host)
        if last_request is not None and interval > 0:
            remaining = interval - (clock.monotonic() - last_request)
            if remaining > 0:
                clock.sleep(remaining)
        self._last_request_by_host[host] = clock.monotonic()

    def _retry_wait_seconds(self, response: RecordedResponse, retries_done: int) -> float:
        lowered = {name.lower(): value for name, value in response.headers.items()}
        raw_value = lowered.get("retry-after", "").strip()
        cap = self._settings.retry_after_cap_seconds
        if not raw_value:
            return min(2.0 ** (retries_done + 1), cap)
        try:
            seconds = float(raw_value)
        except ValueError:
            seconds = self._seconds_until_date(raw_value)
        if not math.isfinite(seconds):
            return 0.0
        return min(max(seconds, 0.0), cap)

    def _seconds_until_date(self, raw_value: str) -> float:
        try:
            moment = parsedate_to_datetime(raw_value)
        except (TypeError, ValueError):
            return 0.0
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return (moment - self._parts.clock.now_utc()).total_seconds()

    def _log(self, event: str, request: OutgoingRequest, status: int) -> None:
        self._parts.logger.event(
            MODULE_ID,
            "INFO",
            event,
            {"method": request.method, "host": request.host, "status": status},
        )
