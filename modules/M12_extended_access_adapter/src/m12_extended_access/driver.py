import builtins
from contextlib import AbstractContextManager
from typing import Protocol, Self

from m11_staging_guard.contracts import SessionCookie


class BrowserStepError(builtins.Exception):
    status_code: int | None = None
    selector_key: str | None = None

    @classmethod
    def navigation(cls, url: str, reason: str) -> Self:
        return cls(f"Navigation to {url} failed: {reason}")

    @classmethod
    def http_status(cls, url: str, status: int) -> Self:
        error = cls(f"Endpoint {url} answered HTTP {status}")
        error.status_code = status
        return error

    @classmethod
    def no_match(cls, selector_key: str) -> Self:
        error = cls(f"No element matched the {selector_key} selector")
        error.selector_key = selector_key
        return error

    @classmethod
    def launch_failed(cls, reason: str) -> Self:
        return cls(f"The browser could not start: {reason}")


class BrowserPage(Protocol):
    def open(self, url: str) -> int | None: ...

    def current_url(self) -> str: ...

    def has_match(self, selector: str) -> bool: ...

    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None: ...

    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None: ...

    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]: ...

    def user_agent(self) -> str: ...


class BrowserLauncher(Protocol):
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]: ...
