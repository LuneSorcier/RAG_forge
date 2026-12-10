from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Protocol, override
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import ProviderResponseInvalid, ProviderTimeout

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
        try:
            return (urlsplit(self.url).hostname or "").lower()
        except ValueError:
            return ""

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


def wire_url(request: OutgoingRequest) -> str:
    extra = [*request.params.items(), *request.secret_params.items()]
    if not extra:
        return request.url
    parts = urlsplit(request.url)
    pairs = [*parse_qsl(parts.query, keep_blank_values=True), *extra]
    return urlunsplit(parts._replace(query=urlencode(pairs)))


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
        try:
            url = wire_url(request)
            response = self._client.request(
                request.method,
                url,
                headers=dict(request.headers),
                json=request.json_body,
                data=request.form,
            )
        except httpx.TimeoutException:
            message = f"No answer from {request.url} within {self._timeout_seconds:g} seconds"
            raise ProviderTimeout(message) from None
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            message = f"The request to {request.url} failed before an answer arrived"
            raise ProviderResponseInvalid(message) from None
        return RecordedResponse(
            status=response.status_code,
            headers=dict(response.headers),
            body=response.text,
        )

    def close(self) -> None:
        self._client.close()
