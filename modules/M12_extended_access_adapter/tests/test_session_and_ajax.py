from pathlib import Path
from typing import Self, cast

import pytest
from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from m02_runtime.api import open_runtime
from m02_runtime.contracts import Cancelled, RuntimeOpenRequest
from m12_extended_access import playwright_driver
from m12_extended_access.driver import BrowserStepError
from m12_extended_access.playwright_driver import PlaywrightLauncher, PlaywrightPage

SECRET_COOKIE: str = "sess-secret-987654"
SECRET_TOKEN: str = "jwt-token-abcdef"
ERR_CLOSED: str = "closed"
ERR_TIMEOUT: str = "timeout"


class _FakePlaywrightPage:
    def __init__(self) -> None:
        self.default_timeout: float = 0.0

    def set_default_timeout(self, timeout: float) -> None:
        self.default_timeout = timeout


class _FakeContext:
    def __init__(self, state_payload: dict[str, object], *, fail_state: bool = False) -> None:
        self._state_payload = state_payload
        self._fail_state = fail_state
        self.state_calls: list[dict[str, object]] = []

    def new_page(self) -> _FakePlaywrightPage:
        return _FakePlaywrightPage()

    def storage_state(self, **kwargs: object) -> dict[str, object]:
        self.state_calls.append(dict(kwargs))
        if self._fail_state:
            raise PlaywrightError(ERR_CLOSED)
        return self._state_payload


class _FakeBrowser:
    def __init__(
        self,
        contexts_log: list[dict[str, object]],
        state_payload: dict[str, object],
        *,
        fail_state: bool = False,
    ) -> None:
        self._contexts_log = contexts_log
        self._state_payload = state_payload
        self._fail_state = fail_state
        self.closed = False
        self.last_context: _FakeContext | None = None

    def new_context(self, **kwargs: object) -> _FakeContext:
        self._contexts_log.append(dict(kwargs))
        self.last_context = _FakeContext(self._state_payload, fail_state=self._fail_state)
        return self.last_context

    def close(self) -> None:
        self.closed = True


class _FakePlaywrightRuntime:
    def __init__(
        self,
        browsers: list[_FakeBrowser],
        contexts_log: list[dict[str, object]],
        state_payload: dict[str, object],
        *,
        fail_state: bool = False,
    ) -> None:
        self._browsers = browsers
        self._contexts_log = contexts_log
        self._state_payload = state_payload
        self._fail_state = fail_state
        self.chromium = self

    def launch(self, *, headless: bool) -> _FakeBrowser:
        _ = headless
        browser = _FakeBrowser(self._contexts_log, self._state_payload, fail_state=self._fail_state)
        self._browsers.append(browser)
        return browser

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *details: object) -> None:
        _ = details


def _sample_state() -> dict[str, object]:
    return {
        "cookies": [
            {"name": "sid", "value": SECRET_COOKIE, "domain": "portal.test", "path": "/"},
            {"name": "flag", "value": "1", "domain": "portal.test", "path": "/"},
        ],
        "origins": [
            {
                "origin": "https://portal.test",
                "localStorage": [{"name": "auth", "value": SECRET_TOKEN}],
            }
        ],
    }


def test_launcher_reuses_in_memory_storage_state_and_redacts_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers: list[_FakeBrowser] = []
    contexts_log: list[dict[str, object]] = []
    state = _sample_state()
    monkeypatch.setattr(
        playwright_driver,
        "sync_playwright",
        lambda: _FakePlaywrightRuntime(browsers, contexts_log, state),
    )
    browsers_dir = tmp_path / "browsers"
    browsers_dir.mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        launcher = PlaywrightLauncher(browsers_dir, 5.0, logger=ctx.logger)
        with launcher.launch(headless=False):
            pass
        with launcher.launch(headless=False):
            pass
        isolated = PlaywrightLauncher(browsers_dir, 5.0, logger=ctx.logger)
        with isolated.launch(headless=True):
            pass
        redacted = ctx.logger.redact_text(f"a={SECRET_COOKIE} b={SECRET_TOKEN} c=1")
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")

    assert contexts_log[0] == {}
    assert contexts_log[1] == {"storage_state": state}
    assert contexts_log[2] == {}
    assert browsers[0].last_context is not None
    assert browsers[0].last_context.state_calls == [{}]
    assert all(browser.closed for browser in browsers)
    assert list(browsers_dir.rglob("*")) == []
    assert SECRET_COOKIE not in redacted
    assert SECRET_TOKEN not in redacted
    assert "c=1" in redacted
    assert SECRET_COOKIE not in log_text
    assert SECRET_TOKEN not in log_text


def test_launcher_always_closes_browser_on_cancel_error_and_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers: list[_FakeBrowser] = []
    contexts_log: list[dict[str, object]] = []
    monkeypatch.setattr(
        playwright_driver,
        "sync_playwright",
        lambda: _FakePlaywrightRuntime(browsers, contexts_log, _sample_state(), fail_state=True),
    )
    launcher = PlaywrightLauncher(tmp_path, 5.0)
    with pytest.raises(Cancelled), launcher.launch(headless=True):
        raise Cancelled
    with pytest.raises(BrowserStepError), launcher.launch(headless=True):
        raise BrowserStepError.no_match("download_link")
    assert len(browsers) == 2
    assert all(browser.closed for browser in browsers)


class _StubLocator:
    def __init__(self, page: "_AjaxStubPage", selector: str) -> None:
        self._page = page
        self._selector = selector
        self.first = self

    def fill(self, text: str, *, timeout: float) -> None:
        _ = timeout
        if self._page.fail_fill:
            raise PlaywrightTimeoutError(ERR_TIMEOUT)
        self._page.actions.append(f"fill:{self._selector}:{text}")

    def press(self, key: str, *, timeout: float) -> None:
        _ = timeout
        self._page.actions.append(f"press:{key}")

    def click(self, *, timeout: float) -> None:
        _ = timeout
        if self._page.fail_click:
            raise PlaywrightError(ERR_CLOSED)
        self._page.actions.append(f"click:{self._selector}")


class _AjaxStubPage:
    def __init__(
        self,
        *,
        timeout_networkidle: bool = False,
        fail_fill: bool = False,
        fail_click: bool = False,
    ) -> None:
        self.timeout_networkidle = timeout_networkidle
        self.fail_fill = fail_fill
        self.fail_click = fail_click
        self.actions: list[str] = []
        self.waits: list[str] = []

    @property
    def url(self) -> str:
        return "https://spa.test/search"

    def locator(self, selector: str) -> _StubLocator:
        return _StubLocator(self, selector)

    def wait_for_load_state(self, state: str, *, timeout: float) -> None:
        _ = timeout
        self.waits.append(state)
        if state == "networkidle" and self.timeout_networkidle:
            raise PlaywrightTimeoutError(ERR_TIMEOUT)


def test_fill_and_submit_handles_spa_ajax_and_propagates_real_action_errors() -> None:
    spa = _AjaxStubPage(timeout_networkidle=True)
    spa_page = PlaywrightPage(cast("BrowserContext", object()), cast("Page", spa), 5000.0)
    spa_page.fill_and_submit("input.q", "10.1000/abc", None)
    assert spa.actions == ["fill:input.q:10.1000/abc", "press:Enter"]
    assert spa.waits == ["load", "networkidle"]

    nav = _AjaxStubPage(timeout_networkidle=False)
    nav_page = PlaywrightPage(cast("BrowserContext", object()), cast("Page", nav), 5000.0)
    nav_page.fill_and_submit("input.q", "10.1000/abc", "button.go")
    assert nav.actions == ["fill:input.q:10.1000/abc", "click:button.go"]
    assert nav.waits == ["load", "networkidle"]

    bad_click = _AjaxStubPage(fail_click=True)
    bad_page = PlaywrightPage(cast("BrowserContext", object()), cast("Page", bad_click), 5000.0)
    with pytest.raises(BrowserStepError):
        bad_page.fill_and_submit("input.q", "10.1000/abc", "button.go")

    bad_fill = _AjaxStubPage(fail_fill=True)
    bad_fill_page = PlaywrightPage(cast("BrowserContext", object()), cast("Page", bad_fill), 5000.0)
    with pytest.raises(BrowserStepError):
        bad_fill_page.fill_and_submit("input.q", "10.1000/abc", None)
