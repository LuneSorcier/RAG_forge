import secrets
from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import Request

from m17_web_ui.contracts import ALLOWED_HOSTS, AUTH_HEADER_NAME, AUTH_QUERY_NAME, WebUiError

type RequestGuard = Callable[[Request], None]


def is_loopback_origin(origin: str) -> bool:
    return urlsplit(origin).hostname in ALLOWED_HOSTS


def _matches(supplied: str, token: str) -> bool:
    return secrets.compare_digest(supplied.encode("utf-8"), token.encode("utf-8"))


def _refuse_foreign_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and not is_loopback_origin(origin):
        raise WebUiError.forbidden()


def post_guard(token: str) -> RequestGuard:
    def guard(request: Request) -> None:
        _refuse_foreign_origin(request)
        if not _matches(request.headers.get(AUTH_HEADER_NAME, ""), token):
            raise WebUiError.forbidden()

    return guard


def read_guard(token: str) -> RequestGuard:
    def guard(request: Request) -> None:
        _refuse_foreign_origin(request)
        supplied = request.headers.get(AUTH_HEADER_NAME) or request.query_params.get(
            AUTH_QUERY_NAME, ""
        )
        if not _matches(supplied, token):
            raise WebUiError.forbidden()

    return guard
