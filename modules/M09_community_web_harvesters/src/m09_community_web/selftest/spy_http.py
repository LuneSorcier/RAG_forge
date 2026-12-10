from collections.abc import Mapping
from dataclasses import dataclass
from typing import override

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import PoliteHttpClient


@dataclass(frozen=True)
class SpyCall:
    method: str
    url: str
    params: dict[str, str]
    json_body: dict[str, JsonValue] | None
    form: dict[str, str] | None
    header_names: tuple[str, ...]
    secret_param_names: tuple[str, ...]


class SpyHttpClient(PoliteHttpClient):
    def __init__(self, delegate: PoliteHttpClient) -> None:
        self._delegate = delegate
        self.calls: list[SpyCall] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.calls.append(
            SpyCall(
                method="GET",
                url=url,
                params=dict(params),
                json_body=None,
                form=None,
                header_names=tuple(sorted((headers or {}).keys())),
                secret_param_names=tuple(sorted((secret_params or {}).keys())),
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
            SpyCall(
                method="GET",
                url=url,
                params=dict(params),
                json_body=None,
                form=None,
                header_names=tuple(sorted((headers or {}).keys())),
                secret_param_names=tuple(sorted((secret_params or {}).keys())),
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
        self.calls.append(
            SpyCall(
                method="POST",
                url=url,
                params={},
                json_body=dict(body),
                form=None,
                header_names=tuple(sorted((headers or {}).keys())),
                secret_param_names=(),
            )
        )
        return self._delegate.post_json(url, body, headers)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.calls.append(
            SpyCall(
                method="POST",
                url=url,
                params={},
                json_body=None,
                form=dict(form),
                header_names=tuple(sorted((headers or {}).keys())),
                secret_param_names=(),
            )
        )
        return self._delegate.post_form(url, form, headers)
