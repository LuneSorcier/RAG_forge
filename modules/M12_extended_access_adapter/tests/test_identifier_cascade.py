from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget, SessionCookie
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.config_loading import identifier_for, identifiers_for
from m12_extended_access.contracts import (
    AdapterSelectors,
    ExtendedSourceEntry,
    HandoffDecision,
    HandoffNotice,
    OperatorHandoff,
    RequestDelayRange,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage

PRIMARY_URL: str = "https://portal.test/"
BACKUP_URL: str = "https://backup.test/"


class _CascadePage(BrowserPage):
    def __init__(
        self,
        matching_identifiers: set[str],
        *,
        statuses: dict[str, int] | None = None,
    ) -> None:
        self._matching = matching_identifiers
        self._statuses = statuses or {}
        self._url = ""
        self._last_query = ""
        self.typed: list[tuple[str, str]] = []
        self.opens: list[str] = []

    @override
    def open(self, url: str) -> int | None:
        self.opens.append(url)
        self._url = url
        return self._statuses.get(url, 200)

    @override
    def current_url(self) -> str:
        return self._url

    @override
    def has_match(self, selector: str) -> bool:
        return selector == "input.search"

    @override
    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None:
        _ = names
        if selector == "a.pdf" and self._last_query in self._matching:
            return f"/files/{self._last_query}.pdf"
        return None

    @override
    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None:
        _ = (selector, submit_selector)
        self._last_query = text
        self.typed.append((self._url, text))

    @override
    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]:
        _ = url
        return ()

    @override
    def user_agent(self) -> str:
        return "CascadeAgent/1.0"


class _CascadeLauncher(BrowserLauncher):
    def __init__(self, page: _CascadePage) -> None:
        self._page = page

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        _ = headless
        return self._session()

    @contextmanager
    def _session(self) -> Iterator[BrowserPage]:
        yield self._page


class _SkipHandoff(OperatorHandoff):
    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        _ = notice
        return HandoffDecision(action="skip")


def _entry() -> ExtendedSourceEntry:
    return ExtendedSourceEntry(
        enabled=True,
        adapter="portal",
        base_url=PRIMARY_URL,
        supported_identifiers=("doi", "isbn", "title"),
    )


def _target() -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/miss"),
        source_kind="academic_paper",
        title="Marine Ascidian Aquaculture",
        doi="10.1000/miss",
        isbn="9780123456789",
    )


def _plan(urls: tuple[str, ...]) -> SourcePlan:
    selectors = AdapterSelectors(search_input="input.search", download_link="a.pdf")
    return SourcePlan("portal", _entry(), selectors, urls)


def test_identifiers_for_returns_ordered_deduplicated_values_and_keeps_identifier_for() -> None:
    entry = _entry()
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1/a"),
        source_kind="book",
        title="10.1/a",
        doi="10.1/a",
        isbn="9780123456789",
    )
    assert identifiers_for(entry, target) == ("10.1/a", "9780123456789")
    assert identifier_for(entry, target) == "10.1/a"
    no_doi = _target().model_copy(update={"doi": None})
    assert identifiers_for(entry, no_doi) == ("9780123456789", "Marine Ascidian Aquaculture")


def test_adapter_cascades_doi_to_isbn_and_title_on_same_endpoint(tmp_path: Path) -> None:
    page = _CascadePage({"Marine Ascidian Aquaculture"})
    settings = AccessSettings("full_auto", RequestDelayRange(min=0.0, max=0.0), 3, configured=True)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        adapter = ExtendedAccessAdapter(
            ctx,
            (_plan((PRIMARY_URL, BACKUP_URL)),),
            settings,
            _SkipHandoff(),
            _CascadeLauncher(page),
        )
        result = adapter.find(_target())
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")
    assert result.status == "resolved_url"
    assert result.resolved_url == "https://portal.test/files/Marine Ascidian Aquaculture.pdf"
    assert page.typed == [
        (PRIMARY_URL, "10.1000/miss"),
        (PRIMARY_URL, "9780123456789"),
        (PRIMARY_URL, "Marine Ascidian Aquaculture"),
    ]
    assert BACKUP_URL not in page.opens
    assert "identifier_fallback" in log_text
    assert "endpoint_failure" not in log_text


def test_adapter_counts_single_failure_after_all_identifiers_miss_and_fails_fast_on_http_503(
    tmp_path: Path,
) -> None:
    miss_page = _CascadePage(set())
    settings = AccessSettings("full_auto", RequestDelayRange(min=0.0, max=0.0), 3, configured=True)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        miss_adapter = ExtendedAccessAdapter(
            ctx,
            (_plan((PRIMARY_URL,)),),
            settings,
            _SkipHandoff(),
            _CascadeLauncher(miss_page),
        )
        assert [miss_adapter.find(_target()).status for _ in range(4)] == ["unavailable"] * 4
        assert miss_page.opens.count(PRIMARY_URL) == 9

        err_page = _CascadePage(set(), statuses={PRIMARY_URL: 503})
        err_adapter = ExtendedAccessAdapter(
            ctx,
            (_plan((PRIMARY_URL, BACKUP_URL)),),
            settings,
            _SkipHandoff(),
            _CascadeLauncher(err_page),
        )
        err_adapter.find(_target())
        assert err_page.opens.count(PRIMARY_URL) == 1
        assert BACKUP_URL in err_page.opens
