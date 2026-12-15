import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Protocol, override
from urllib.parse import parse_qsl, quote, quote_plus, urlencode, urlsplit, urlunsplit

import httpx

from m02_runtime.api import build_tls_ssl_context
from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import ProviderResponseInvalid, ProviderTimeout

type HttpMethod = Literal["GET", "POST"]
URL_QUERY_OR_USERINFO_PATTERN: re.Pattern[str] = re.compile(r"https?://[^\s'\"]+")
EMAIL_PATTERN: re.Pattern[str] = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~%-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    re.IGNORECASE,
)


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


def _strip_url_sensitive(match: re.Match[str]) -> str:
    raw_url = match.group(0)
    try:
        parts = urlsplit(raw_url)
    except ValueError:
        return raw_url
    clean_netloc = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit(parts._replace(netloc=clean_netloc, query="", fragment=""))


def _sanitize_error_detail(text: str, secret_values: Iterable[str]) -> str:
    cleaned = text
    for raw in secret_values:
        if not raw:
            continue
        for variant in (raw, quote(raw, safe=""), quote_plus(raw)):
            if variant:
                cleaned = cleaned.replace(variant, "***")
    cleaned = URL_QUERY_OR_USERINFO_PATTERN.sub(_strip_url_sensitive, cleaned)
    return EMAIL_PATTERN.sub("***", cleaned)


class HttpxWire(Wire):
    def __init__(self, timeout_seconds: float, user_agent: str, *, trust_env: bool = True) -> None:
        self._timeout_seconds = timeout_seconds
        self._user_agent = user_agent
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": user_agent},
            follow_redirects=True,
            trust_env=trust_env,
            verify=build_tls_ssl_context(),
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
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
            detail = _sanitize_error_detail(str(error), request.secret_params.values())
            message = (
                f"The request to {request.url} failed before an answer arrived "
                f"({type(error).__name__}: {detail})"
            )
            raise ProviderResponseInvalid(message) from None
        return RecordedResponse(
            status=response.status_code,
            headers=dict(response.headers),
            body=response.text,
        )

    def close(self) -> None:
        self._client.close()
