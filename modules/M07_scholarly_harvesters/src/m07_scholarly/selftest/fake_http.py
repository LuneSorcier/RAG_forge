from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import override

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import PoliteHttpClient, ProviderResponseInvalid

type JsonResponder = Callable[["HttpCall"], JsonValue]
type TextResponder = Callable[["HttpCall"], str]


@dataclass(frozen=True)
class HttpCall:
    method: str
    url: str
    params: dict[str, str]
    headers: dict[str, str]
    secret_params: dict[str, str]


class FakeHttpClient(PoliteHttpClient):
    def __init__(
        self,
        *,
        json_responder: JsonResponder | None = None,
        text_responder: TextResponder | None = None,
    ) -> None:
        self._json_responder = json_responder
        self._text_responder = text_responder
        self.calls: list[HttpCall] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        call = HttpCall(
            method="GET",
            url=url,
            params=dict(params),
            headers=dict(headers or {}),
            secret_params=dict(secret_params or {}),
        )
        self.calls.append(call)
        if self._json_responder is None:
            message = f"Unexpected JSON request to {url}"
            raise ProviderResponseInvalid(message)
        return self._json_responder(call)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        call = HttpCall(
            method="GET",
            url=url,
            params=dict(params),
            headers=dict(headers or {}),
            secret_params=dict(secret_params or {}),
        )
        self.calls.append(call)
        if self._text_responder is None:
            message = f"Unexpected text request to {url}"
            raise ProviderResponseInvalid(message)
        return self._text_responder(call)

    @override
    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (body, headers)
        message = f"Unexpected POST JSON request to {url}"
        raise ProviderResponseInvalid(message)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (form, headers)
        message = f"Unexpected POST form request to {url}"
        raise ProviderResponseInvalid(message)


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
        self.calls.append(
            HttpCall(
                method="GET",
                url=url,
                params=dict(params),
                headers=dict(headers or {}),
                secret_params=dict(secret_params or {}),
            )
        )
        return self._delegate.get_json(url, params, headers, secret_params)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        self.calls.append(
            HttpCall(
                method="GET",
                url=url,
                params=dict(params),
                headers=dict(headers or {}),
                secret_params=dict(secret_params or {}),
            )
        )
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
