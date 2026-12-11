from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import override

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, ExecutionMode, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget, SessionCookie
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.contracts import (
    AdapterSelectors,
    ExtendedSourceEntry,
    HandoffAction,
    HandoffDecision,
    HandoffNotice,
    OperatorHandoff,
    RequestDelayRange,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError

PORTAL = "https://portal.test/"
BACKUP = "https://backup.test/"
SIGNIN = "https://signin.test/"
DOI = "10.1000/demo"


@dataclass(frozen=True)
class FakeScreen:
    matches: Mapping[str, Mapping[str, str]]
    status: int = 200
    submit_to: str | None = None


class FakePage(BrowserPage):
    def __init__(self, site: dict[str, FakeScreen]) -> None:
        self.site = site
        self.url = ""
        self.visits: list[str] = []
        self.typed: list[tuple[str, str | None]] = []

    @override
    def open(self, url: str) -> int | None:
        self.visits.append(url)
        if url not in self.site:
            raise BrowserStepError.navigation(url, "refused")
        self.url = url
        return self.site[url].status

    @override
    def current_url(self) -> str:
        return self.url

    @override
    def has_match(self, selector: str) -> bool:
        return selector in self.site[self.url].matches

    @override
    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None:
        attributes = self.site[self.url].matches.get(selector, {})
        return next((attributes[name] for name in names if attributes.get(name)), None)

    @override
    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None:
        self.typed.append((text, submit_selector))
        destination = self.site[self.url].submit_to
        if destination is None:
            raise BrowserStepError.navigation(self.url, "no navigation")
        self.url = destination

    @override
    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]:
        return (
            SessionCookie(name="sid", value=SecretStr("cookie-v"), domain="portal.test", path="/"),
        )

    @override
    def user_agent(self) -> str:
        return "FakeAgent/1.0"


class FakeLauncher(BrowserLauncher):
    def __init__(self, page: FakePage) -> None:
        self.page = page
        self.headless_requests: list[bool] = []

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        self.headless_requests.append(headless)
        return self._session()

    @contextmanager
    def _session(self) -> Iterator[BrowserPage]:
        yield self.page


class ScriptedHandoff(OperatorHandoff):
    def __init__(self, action: HandoffAction, page: FakePage | None = None) -> None:
        self.action = action
        self.page = page
        self.notices: list[HandoffNotice] = []

    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        self.notices.append(notice)
        if self.page is not None:
            self.page.url = PORTAL + "after-sign-in"
        return HandoffDecision(action=self.action)


def _portal_selectors() -> AdapterSelectors:
    return AdapterSelectors(
        search_input="input.search",
        submit_button="button.go",
        download_link="a.pdf",
        challenge_indicators=("input.password",),
    )


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _plan(urls: tuple[str, ...], selectors: AdapterSelectors | None = None) -> SourcePlan:
    entry = ExtendedSourceEntry(
        enabled=True, adapter="portal", base_url=urls[0], supported_identifiers=("isbn", "doi")
    )
    return SourcePlan("portal", entry, selectors or _portal_selectors(), urls)


def _adapter(
    context: RuntimeContext,
    plans: tuple[SourcePlan, ...],
    page: FakePage,
    mode: ExecutionMode = "full_auto",
    handoff: OperatorHandoff | None = None,
) -> tuple[ExtendedAccessAdapter, FakeLauncher]:
    launcher = FakeLauncher(page)
    settings = AccessSettings(mode, RequestDelayRange(min=0.0, max=0.0), 3)
    adapter = ExtendedAccessAdapter(
        context, plans, settings, handoff or ScriptedHandoff("skip"), launcher
    )
    return adapter, launcher


def _target(doi: str | None = DOI) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:demo"), source_kind="academic_paper", title="T", doi=doi
    )


def _portal_site() -> dict[str, FakeScreen]:
    return {
        PORTAL: FakeScreen(matches={"input.search": {}, "button.go": {}}, submit_to=PORTAL + "r"),
        PORTAL + "r": FakeScreen(matches={"a.pdf": {"href": "/files/x.pdf"}}),
    }


def test_portal_steps_return_link_cookies_and_headers(context: RuntimeContext) -> None:
    page = FakePage(_portal_site())
    adapter, launcher = _adapter(context, (_plan((PORTAL,)),), page)
    result = adapter.find(_target())
    assert result.status == "resolved_url"
    assert result.resolved_url == "https://portal.test/files/x.pdf"
    assert dict(result.request_headers) == {"User-Agent": "FakeAgent/1.0", "Referer": PORTAL + "r"}
    assert result.cookies[0].value.get_secret_value() == "cookie-v"
    assert page.typed == [(DOI, "button.go")]
    assert launcher.headless_requests == [True]


def test_enter_is_pressed_without_submit_and_iframe_src_is_used(context: RuntimeContext) -> None:
    selectors = AdapterSelectors(search_input="input.search", download_link="iframe#pdf")
    site = {
        PORTAL: FakeScreen(matches={"input.search": {}}, submit_to=PORTAL + "r"),
        PORTAL + "r": FakeScreen(matches={"iframe#pdf": {"src": "doc.pdf"}}),
    }
    page = FakePage(site)
    adapter, _ = _adapter(context, (_plan((PORTAL,), selectors),), page)
    result = adapter.find(_target())
    assert result.resolved_url == "https://portal.test/doc.pdf"
    assert page.typed == [(DOI, None)]


def test_full_auto_challenge_defers_without_asking(context: RuntimeContext) -> None:
    page = FakePage({PORTAL: FakeScreen(matches={"input.password": {}})})
    handoff = ScriptedHandoff("done")
    adapter, _ = _adapter(context, (_plan((PORTAL,)),), page, handoff=handoff)
    assert adapter.find(_target()).status == "handoff_deferred"
    assert handoff.notices == []


@pytest.mark.parametrize(
    ("action", "expected"),
    [("skip", "unavailable"), ("timed_out", "handoff_deferred")],
)
def test_review_plan_answers_map_to_results(
    context: RuntimeContext, action: HandoffAction, expected: str
) -> None:
    page = FakePage({PORTAL: FakeScreen(matches={"input.password": {}})})
    handoff = ScriptedHandoff(action)
    adapter, launcher = _adapter(context, (_plan((PORTAL,)),), page, "review_plan", handoff)
    assert adapter.find(_target()).status == expected
    assert handoff.notices[0].timeout_seconds == 3
    assert launcher.headless_requests == [False]


def test_review_plan_done_rechecks_and_continues(context: RuntimeContext) -> None:
    selectors = AdapterSelectors(download_link="a.pdf", challenge_indicators=("input.password",))
    site = {
        PORTAL: FakeScreen(matches={"input.password": {}}),
        PORTAL + "after-sign-in": FakeScreen(matches={"a.pdf": {"href": "p.pdf"}}),
    }
    page = FakePage(site)
    handoff = ScriptedHandoff("done", page)
    adapter, _ = _adapter(context, (_plan((PORTAL,), selectors),), page, "review_plan", handoff)
    result = adapter.find(_target())
    assert result.status == "resolved_url"
    assert result.resolved_url == "https://portal.test/p.pdf"


def test_url_is_skipped_after_three_consecutive_failures(context: RuntimeContext) -> None:
    site = {
        **_portal_site(),
        BACKUP: FakeScreen(matches={"input.search": {}}, submit_to=BACKUP + "r"),
        BACKUP + "r": FakeScreen(matches={}),
    }
    page = FakePage(site)
    adapter, _ = _adapter(context, (_plan((BACKUP, PORTAL)),), page)
    results = [adapter.find(_target()).status for _ in range(5)]
    assert results == ["resolved_url"] * 5
    assert page.visits.count(BACKUP) == 3


def test_http_error_status_counts_as_failure(context: RuntimeContext) -> None:
    page = FakePage({**_portal_site(), BACKUP: FakeScreen(matches={}, status=503)})
    adapter, _ = _adapter(context, (_plan((BACKUP, PORTAL)),), page)
    assert adapter.find(_target()).status == "resolved_url"


def test_target_without_supported_identifier_starts_no_browser(context: RuntimeContext) -> None:
    page = FakePage(_portal_site())
    adapter, launcher = _adapter(context, (_plan((PORTAL,)),), page)
    assert adapter.find(_target(doi=None)).status == "unavailable"
    assert launcher.headless_requests == []


def test_no_plans_means_skipped_unconfigured(context: RuntimeContext) -> None:
    adapter, launcher = _adapter(context, (), FakePage({}))
    assert adapter.find(_target()).status == "skipped_unconfigured"
    assert launcher.headless_requests == []
