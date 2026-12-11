import os
from pathlib import Path
from typing import cast

import pytest
from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError

from m12_extended_access import playwright_driver
from m12_extended_access.driver import BrowserStepError
from m12_extended_access.playwright_driver import PlaywrightLauncher, PlaywrightPage

ONE = "https://one.test/"
CLOSED = "closed"


class BrokenSession:
    def cookies(self, urls: list[str]) -> list[object]:
        _ = urls
        raise PlaywrightError(CLOSED)


class BrokenPage:
    @property
    def url(self) -> str:
        return ONE

    def evaluate(self, script: str) -> object:
        _ = script
        raise PlaywrightError(CLOSED)


def test_playwright_errors_become_step_errors() -> None:
    page = PlaywrightPage(cast("BrowserContext", BrokenSession()), cast("Page", BrokenPage()), 1.0)
    with pytest.raises(BrowserStepError):
        page.cookies_for(ONE)
    with pytest.raises(BrowserStepError):
        page.user_agent()


class FailingPlaywright:
    def __enter__(self) -> object:
        raise PlaywrightError(CLOSED)

    def __exit__(self, *details: object) -> None:
        _ = details


def test_browsers_path_is_restored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(playwright_driver.BROWSERS_PATH_VARIABLE, "before")
    monkeypatch.setattr(playwright_driver, "sync_playwright", FailingPlaywright)
    with pytest.raises(PlaywrightError), PlaywrightLauncher(tmp_path, 1.0).launch(headless=True):
        pass
    assert os.environ[playwright_driver.BROWSERS_PATH_VARIABLE] == "before"
