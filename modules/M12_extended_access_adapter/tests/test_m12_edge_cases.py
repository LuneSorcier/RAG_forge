import json
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import override

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import (
    Cancelled,
    CanonicalSourceId,
    ConfigInvalid,
    JsonValue,
    RuntimeOpenRequest,
)
from m11_staging_guard.contracts import AcquisitionTarget, SessionCookie
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.api import build_extended_access
from m12_extended_access.config_loading import (
    load_mirror_urls,
    load_selector_mapping,
    load_sources_config,
    lookup_adapter,
)
from m12_extended_access.contracts import (
    AdapterSelectors,
    EndpointHealthReport,
    ExtendedSourceEntry,
    ExtendedSourcesConfig,
    HandoffDecision,
    HandoffNotice,
    RequestDelayRange,
    SelectorManifest,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError
from m12_extended_access.health import check_source_endpoints

ONE = "https://one.test/"
TWO = "https://two.test/"
DOI = "10.1/x"


class SitePage(BrowserPage):
    def __init__(self, site: Mapping[str, Mapping[str, str]], statuses: dict[str, int]) -> None:
        self.site = site
        self.statuses = statuses
        self.url = ""
        self.visits: list[str] = []

    @override
    def open(self, url: str) -> int | None:
        self.visits.append(url)
        if url not in self.statuses:
            raise BrowserStepError.navigation(url, "timeout")
        self.url = url
        return self.statuses[url]

    @override
    def current_url(self) -> str:
        return self.url

    @override
    def has_match(self, selector: str) -> bool:
        return False

    @override
    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None:
        return self.site.get(self.url, {}).get(selector)

    @override
    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None:
        return

    @override
    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]:
        return ()

    @override
    def user_agent(self) -> str:
        return "Edge/1.0"


class Launcher(BrowserLauncher):
    def __init__(self, page: SitePage) -> None:
        self.page = page
        self.launches = 0

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        self.launches += 1
        return self._session()

    @contextmanager
    def _session(self) -> Iterator[BrowserPage]:
        yield self.page


class SkipHandoff:
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        _ = notice
        return HandoffDecision(action="skip")


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _config(**overrides: object) -> dict[str, object]:
    source = {"enabled": True, "adapter": "p", "base_url": ONE, "supported_identifiers": ["doi"]}
    base: dict[str, object] = {
        "schema_version": "1.0",
        "enabled": True,
        "request_delay_seconds": {"min": 0.0, "max": 0.0},
        "health_check_timeout_seconds": 2,
        "human_handoff_timeout_seconds": 3,
        "sources": {"s": source},
    }
    return {**base, **overrides}


def _write(context: RuntimeContext, config: dict[str, object], selectors: str) -> None:
    context.paths.extended_sources_config_file.write_text(json.dumps(config), encoding="utf-8")
    context.paths.selectors_manifest_file.write_text(selectors, encoding="utf-8")


def _target() -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:x"), source_kind="academic_paper", title="T", doi=DOI
    )


def _adapter(
    context: RuntimeContext, plans: tuple[SourcePlan, ...], page: SitePage
) -> tuple[ExtendedAccessAdapter, Launcher]:
    launcher = Launcher(page)
    settings = AccessSettings("full_auto", RequestDelayRange(min=0.0, max=0.0), 3, configured=True)
    return ExtendedAccessAdapter(context, plans, settings, SkipHandoff(), launcher), launcher


def _plan(name: str, urls: tuple[str, ...], selectors: AdapterSelectors) -> SourcePlan:
    entry = ExtendedSourceEntry(
        enabled=True, adapter="p", base_url=urls[0], supported_identifiers=("doi",)
    )
    return SourcePlan(name, entry, selectors, urls)


def test_mirrors_file_must_stay_inside_config(context: RuntimeContext) -> None:
    inside = ExtendedSourcesConfig.model_validate(_config(mirrors_file="config/m.txt"))
    (context.paths.config_dir / "m.txt").write_text(f"{TWO}\n", encoding="utf-8")
    assert load_mirror_urls(context, inside) == (TWO,)
    assert load_mirror_urls(context, ExtendedSourcesConfig.model_validate(_config())) == ()
    outside = ExtendedSourcesConfig.model_validate(_config(mirrors_file="../escape.txt"))
    with pytest.raises(ConfigInvalid):
        load_mirror_urls(context, outside)


@pytest.mark.parametrize(
    "overrides",
    [
        {"health_check_timeout_seconds": 0},
        {"health_check_timeout_seconds": True},
        {"human_handoff_timeout_seconds": -1},
        {"request_delay_seconds": {"min": 5.0, "max": 1.0}},
        {"request_delay_seconds": {"min": True, "max": 1.0}},
        {"bogus": 1},
        {"sources": []},
    ],
)
def test_invalid_sources_config_is_refused(
    context: RuntimeContext, overrides: dict[str, object]
) -> None:
    _write(context, _config(**overrides), "")
    with pytest.raises(ConfigInvalid):
        load_sources_config(context)


def test_contract_validators_reject_blank_and_inverted_values() -> None:
    with pytest.raises(ValidationError):
        RequestDelayRange(min=5.0, max=1.0)
    with pytest.raises(ValidationError):
        AdapterSelectors(download_link="   ")
    with pytest.raises(ValidationError):
        ExtendedSourceEntry.model_validate(
            {"enabled": True, "adapter": " ", "base_url": ONE, "supported_identifiers": ["doi"]}
        )
    with pytest.raises(ValidationError):
        EndpointHealthReport.model_validate(
            {"source_name": "s", "status": "healthy", "http_status": True}
        )


def test_selector_manifest_extras_and_blank_link() -> None:
    blank: dict[str, JsonValue] = {"version": "1", "adapters": {"p": {"download_link": "   "}}}
    assert lookup_adapter(blank, "p").warning_message == (
        "selectors.yaml: adapter p has no download_link"
    )
    with pytest.raises(ConfigInvalid):
        lookup_adapter(
            {"version": "1", "bogus_top": 1, "adapters": {"p": {"download_link": "a"}}}, "p"
        )
    with pytest.raises(ConfigInvalid):
        lookup_adapter({"adapters": {"p": {"download_link": "a"}}}, "p")


def test_blank_download_link_is_invalid_selectors(context: RuntimeContext) -> None:
    _write(context, _config(), "version: '1'\nadapters:\n  p:\n    download_link: '  '\n")
    launcher = Launcher(SitePage({}, {}))
    report = check_source_endpoints(context, launcher)[0]
    assert report.status == "invalid_selectors"
    assert launcher.launches == 0


def test_degraded_keeps_last_http_status(context: RuntimeContext) -> None:
    selectors = "version: '1'\nadapters:\n  p:\n    download_link: a\n"
    _write(context, _config(), selectors)
    report = check_source_endpoints(context, Launcher(SitePage({}, {ONE: 503})))[0]
    assert (report.status, report.http_status) == ("degraded_unavailable", 503)
    timed_out = check_source_endpoints(context, Launcher(SitePage({}, {})))[0]
    assert timed_out.http_status is None


def test_configured_but_degraded_find_is_unavailable(context: RuntimeContext) -> None:
    _write(context, _config(), "version: '1'\nadapters:\n  p:\n    download_link: a\n")
    degraded = (EndpointHealthReport(source_name="s", status="degraded_unavailable"),)
    port = build_extended_access(context, SkipHandoff(), "full_auto", degraded)
    assert port.find(_target()).status == "unavailable"
    _write(context, _config(enabled=False), "")
    port = build_extended_access(context, SkipHandoff(), "full_auto", ())
    assert port.find(_target()).status == "skipped_unconfigured"


def test_multi_step_flow_and_source_order(context: RuntimeContext) -> None:
    steps = AdapterSelectors(download_link="a.dl", result_items="a.res", mirror_links="a.mir")
    site = {
        TWO: {"a.res": "r"},
        TWO + "r": {"a.mir": "m"},
        TWO + "m": {"a.dl": "f.pdf"},
    }
    page = SitePage(site, {ONE: 200, TWO: 200, TWO + "r": 200, TWO + "m": 200})
    plans = (_plan("first", (ONE,), steps), _plan("second", (TWO,), steps))
    adapter, _ = _adapter(context, plans, page)
    result = adapter.find(_target())
    assert result.resolved_url == TWO + "f.pdf"
    assert page.visits == [ONE, TWO, TWO + "r", TWO + "m"]


def test_failure_counter_resets_and_exhausted_urls_start_no_browser(
    context: RuntimeContext,
) -> None:
    selectors = AdapterSelectors(download_link="a.dl")
    page = SitePage({ONE: {"a.dl": "f"}}, {ONE: 200})
    adapter, launcher = _adapter(context, (_plan("s", (ONE,), selectors),), page)
    page.statuses[ONE] = 503
    assert [adapter.find(_target()).status for _ in range(2)] == ["unavailable"] * 2
    page.statuses[ONE] = 200
    assert adapter.find(_target()).status == "resolved_url"
    page.statuses[ONE] = 503
    for _ in range(3):
        adapter.find(_target())
    assert page.visits.count(ONE) == 6
    launches = launcher.launches
    assert adapter.find(_target()).status == "unavailable"
    assert launcher.launches == launches


def test_cancellation_stops_checks_and_find(context: RuntimeContext) -> None:
    _write(context, _config(), "version: '1'\nadapters:\n  p:\n    download_link: a\n")
    context.cancel.cancel()
    with pytest.raises(Cancelled):
        check_source_endpoints(context, Launcher(SitePage({}, {ONE: 200})))
    plan = _plan("s", (ONE,), AdapterSelectors(download_link="a"))
    adapter, _ = _adapter(context, (plan,), SitePage({}, {ONE: 200}))
    with pytest.raises(Cancelled):
        adapter.find(_target())


def test_shipped_yaml_files_validate(context: RuntimeContext) -> None:
    shipped = Path(__file__).resolve().parents[3] / "config"
    example = (shipped / "extended_sources_config.example.yaml").read_text("utf-8")
    context.paths.extended_sources_config_file.write_text(example, encoding="utf-8")
    selectors = (shipped / "selectors.yaml").read_text("utf-8")
    context.paths.selectors_manifest_file.write_text(selectors, encoding="utf-8")
    assert load_sources_config(context) is not None
    SelectorManifest.model_validate(load_selector_mapping(context))
