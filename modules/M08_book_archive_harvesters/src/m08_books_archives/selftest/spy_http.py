from collections.abc import Mapping
from dataclasses import dataclass
from typing import override

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import PoliteHttpClient


@dataclass(frozen=True)
class HttpCall:
    url: str
    params: dict[str, str]


class SpyHttpClient(PoliteHttpClient):
    def __init__(self, delegate: PoliteHttpClient) -> None:
        self._delegate = delegate
        self.calls: list[HttpCall] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.calls.append(HttpCall(url=url, params=dict(params)))
        return self._delegate.get_json(url, params, headers, secret_params)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        self.calls.append(HttpCall(url=url, params=dict(params)))
        return self._delegate.get_text(url, params, headers, secret_params)

    @override
    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        return self._delegate.post_json(url, body, headers)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        return self._delegate.post_form(url, form, headers)
