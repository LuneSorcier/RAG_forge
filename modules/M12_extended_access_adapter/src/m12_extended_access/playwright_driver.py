import os
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from pathlib import Path
from typing import override

from playwright.sync_api import (
    BrowserContext,
    Locator,
    Page,
    Playwright,
    StorageState,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from pydantic import SecretStr

from m02_runtime.api import RunLogger
from m11_staging_guard.contracts import SessionCookie
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError

BROWSERS_PATH_VARIABLE: str = "PLAYWRIGHT_BROWSERS_PATH"
MILLISECONDS: float = 1000.0
POST_SUBMIT_SETTLE_MS: float = 1500.0
MIN_REDACTED_SECRET_LEN: int = 6


def _redact_secret(logger: RunLogger, value: str | None) -> None:
    if value is not None and len(value) >= MIN_REDACTED_SECRET_LEN:
        logger.redact_value(value)


def _redact_storage_state(state: StorageState, logger: RunLogger | None) -> None:
    if logger is None:
        return
    for cookie in state.get("cookies", ()):
        _redact_secret(logger, cookie.get("value"))
    for origin in state.get("origins", ()):
        for item in origin.get("localStorage", ()):
            _redact_secret(logger, item.get("value"))


class PlaywrightPage(BrowserPage):
    def __init__(self, session: BrowserContext, page: Page, timeout_ms: float) -> None:
        self._session = session
        self._page = page
        self._timeout_ms = timeout_ms

    @override
    def open(self, url: str) -> int | None:
        try:
            response = self._page.goto(url, wait_until="load", timeout=self._timeout_ms)
        except PlaywrightError as error:
            raise BrowserStepError.navigation(url, error.message) from error
        return None if response is None else response.status

    @override
    def current_url(self) -> str:
        return self._page.url

    @override
    def has_match(self, selector: str) -> bool:
        try:
            return self._page.locator(selector).count() > 0
        except PlaywrightError:
            return False

    @override
    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None:
        element = self._page.locator(selector).first
        try:
            element.wait_for(state="attached", timeout=self._timeout_ms)
            for name in names:
                value = element.get_attribute(name, timeout=self._timeout_ms)
                if value and value.strip():
                    return value.strip()
        except PlaywrightError:
            return None
        return None

    def _trigger_submit(self, box: Locator, submit_selector: str | None) -> None:
        if submit_selector is None:
            box.press("Enter", timeout=self._timeout_ms)
            return
        self._page.locator(submit_selector).first.click(timeout=self._timeout_ms)

    def _wait_after_submit(self) -> None:
        settle_ms = min(POST_SUBMIT_SETTLE_MS, self._timeout_ms)
        with suppress(PlaywrightTimeoutError):
            self._page.wait_for_load_state("load", timeout=self._timeout_ms)
        with suppress(PlaywrightTimeoutError):
            self._page.wait_for_load_state("networkidle", timeout=settle_ms)

    @override
    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None:
        try:
            box = self._page.locator(selector).first
            box.fill(text, timeout=self._timeout_ms)
            self._trigger_submit(box, submit_selector)
            self._wait_after_submit()
        except PlaywrightError as error:
            raise BrowserStepError.navigation(self._page.url, error.message) from error

    @override
    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]:
        try:
            cookies = self._session.cookies([url])
        except PlaywrightError as error:
            raise BrowserStepError.navigation(self._page.url, error.message) from error
        found: list[SessionCookie] = []
        for cookie in cookies:
            name = cookie.get("name", "")
            domain = cookie.get("domain", "")
            if name and domain:
                found.append(
                    SessionCookie(
                        name=name,
                        value=SecretStr(cookie.get("value", "")),
                        domain=domain,
                        path=cookie.get("path", "/") or "/",
                    )
                )
        return tuple(found)

    @override
    def user_agent(self) -> str:
        try:
            return str(self._page.evaluate("() => navigator.userAgent"))
        except PlaywrightError as error:
            raise BrowserStepError.navigation(self._page.url, error.message) from error


class PlaywrightLauncher(BrowserLauncher):
    def __init__(
        self,
        browsers_dir: Path,
        timeout_seconds: float,
        *,
        logger: RunLogger | None = None,
    ) -> None:
        self._browsers_dir = browsers_dir
        self._timeout_ms = timeout_seconds * MILLISECONDS
        self._logger = logger
        self._storage_state: StorageState | None = None

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        return self._session(headless=headless)

    @contextmanager
    def _session(self, *, headless: bool) -> Iterator[BrowserPage]:
        previous = os.environ.get(BROWSERS_PATH_VARIABLE)
        os.environ[BROWSERS_PATH_VARIABLE] = str(self._browsers_dir)
        try:
            with sync_playwright() as driver:
                yield from self._browse(driver, headless=headless)
        finally:
            if previous is None:
                os.environ.pop(BROWSERS_PATH_VARIABLE, None)
            else:
                os.environ[BROWSERS_PATH_VARIABLE] = previous

    def _capture_state(self, session: BrowserContext) -> None:
        try:
            state = session.storage_state()
        except PlaywrightError:
            return
        _redact_storage_state(state, self._logger)
        self._storage_state = state

    def _browse(self, driver: Playwright, *, headless: bool) -> Iterator[BrowserPage]:
        try:
            browser = driver.chromium.launch(headless=headless)
        except PlaywrightError as error:
            raise BrowserStepError.launch_failed(error.message) from error
        try:
            session = (
                browser.new_context(storage_state=self._storage_state)
                if self._storage_state is not None
                else browser.new_context()
            )
            page = session.new_page()
            page.set_default_timeout(self._timeout_ms)
            try:
                yield PlaywrightPage(session, page, self._timeout_ms)
            finally:
                self._capture_state(session)
        finally:
            browser.close()
