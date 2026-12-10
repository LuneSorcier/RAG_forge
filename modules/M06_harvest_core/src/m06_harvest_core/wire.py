from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Protocol, override
from urllib.parse import urlsplit

import httpx

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import ProviderTimeout

type HttpMethod = Literal["GET", "POST"]


@dataclass(frozen=True)
class OutgoingRequest:
    method: HttpMethod
    url: str
    params: Mapping[str, str] = MappingProxyType({})
    secret_params: Mapping[str, str] = MappingProxyType({})
    headers: Mapping[str, str] = MappingProxyType({})
    json_body: Mapping[str, JsonValue] | None = None
    form: Mapping[str, str] | None = None

    @property
    def host(self) -> str:
        return (urlsplit(self.url).hostname or "").lower()

    def fixture_payload(self) -> Mapping[str, JsonValue]:
        if self.json_body is not None:
            return self.json_body
        if self.form is not None:
            return dict(self.form)
        return dict(self.params)


@dataclass(frozen=True)
class RecordedResponse:
    status: int
    headers: Mapping[str, str]
    body: str


class Wire(Protocol):
    def send(self, request: OutgoingRequest) -> RecordedResponse: ...


class HttpxWire(Wire):
    def __init__(self, timeout_seconds: float, user_agent: str, *, trust_env: bool = True) -> None:
        self._timeout_seconds = timeout_seconds
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": user_agent},
            follow_redirects=True,
            trust_env=trust_env,
        )

    @override
    def send(self, request: OutgoingRequest) -> RecordedResponse:
        wire_params = {**request.params, **request.secret_params}
        try:
            response = self._client.request(
                request.method,
                request.url,
                params=wire_params or None,
                headers=dict(request.headers),
                json=request.json_body,
                data=request.form,
            )
        except httpx.TimeoutException as error:
            message = f"No answer from {request.url} within {self._timeout_seconds:g} seconds"
            raise ProviderTimeout(message) from error
        return RecordedResponse(
            status=response.status_code,
            headers=dict(response.headers),
            body=response.text,
        )

    def close(self) -> None:
        self._client.close()
