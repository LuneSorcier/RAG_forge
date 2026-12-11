import json
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget, SessionCookie
from m12_extended_access import browser_install
from m12_extended_access.api import is_configured
from m12_extended_access.assembly import build_plans
from m12_extended_access.config_loading import (
    endpoint_order,
    identifier_for,
    load_mirror_urls,
    load_selector_mapping,
    load_sources_config,
    lookup_adapter,
)
from m12_extended_access.contracts import ENDPOINT_WARNING, ExtendedSourceEntry
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError
from m12_extended_access.health import check_source_endpoints
from m12_extended_access.selftest.checks_setup import count_web_addresses

BASE = "https://base.test/"
BACKUP = "https://backup.test/"
MIRROR = "https://mirror.test/"
SELECTORS = "version: '1'\nadapters:\n  portal:\n    download_link: a.pdf\n"


class StatusPage(BrowserPage):
    def __init__(self, statuses: dict[str, int]) -> None:
        self.statuses = statuses
        self.visits: list[str] = []

    @override
    def open(self, url: str) -> int | None:
        self.visits.append(url)
        if url not in self.statuses:
            raise BrowserStepError.navigation(url, "timeout")
        return self.statuses[url]

    @override
    def current_url(self) -> str:
        return self.visits[-1]

    @override
    def has_match(self, selector: str) -> bool:
        return False

    @override
    def first_attribute(self, selector: str, names: tuple[str, ...]) -> str | None:
        return None

    @override
    def fill_and_submit(self, selector: str, text: str, submit_selector: str | None) -> None:
        return

    @override
    def cookies_for(self, url: str) -> tuple[SessionCookie, ...]:
        return ()

    @override
    def user_agent(self) -> str:
        return "Probe/1.0"


class CountingLauncher(BrowserLauncher):
    def __init__(self, page: StatusPage) -> None:
        self.page = page
        self.launches = 0

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        self.launches += 1
        return self._session()

    @contextmanager
    def _session(self) -> Iterator[BrowserPage]:
        yield self.page


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _write_config(
    context: RuntimeContext, base_url: str, adapter: str = "portal", *, enabled: bool = True
) -> None:
    config = {
        "schema_version": "1.0",
        "enabled": enabled,
        "request_delay_seconds": {"min": 0.0, "max": 0.0},
        "health_check_timeout_seconds": 2,
        "human_handoff_timeout_seconds": 3,
        "sources": {
            "first": {
                "enabled": True,
                "adapter": adapter,
                "base_url": base_url,
                "fallback_urls": [BACKUP],
                "supported_identifiers": ["doi"],
            }
        },
    }
    context.paths.extended_sources_config_file.write_text(json.dumps(config), encoding="utf-8")
    context.paths.selectors_manifest_file.write_text(SELECTORS, encoding="utf-8")


def _entry(identifiers: Sequence[str]) -> ExtendedSourceEntry:
    return ExtendedSourceEntry.model_validate(
        {"enabled": True, "adapter": "a", "base_url": BASE, "supported_identifiers": identifiers}
    )


def test_placeholder_or_disabled_config_is_not_configured(context: RuntimeContext) -> None:
    assert not is_configured(context)
    _write_config(context, "https://<your-mirror-domain>.com")
    assert not is_configured(context)
    _write_config(context, BASE, enabled=False)
    assert not is_configured(context)
    _write_config(context, BASE)
    assert is_configured(context)


def test_identifier_follows_supported_order() -> None:
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("isbn:1"), source_kind="book", title="Book", isbn="978"
    )
    assert identifier_for(_entry(["doi", "isbn", "title"]), target) == "978"
    assert identifier_for(_entry(["title"]), target) == "Book"
    assert identifier_for(_entry(["doi"]), target) is None


def test_endpoint_order_uses_base_fallbacks_then_mirrors(context: RuntimeContext) -> None:
    _write_config(context, BASE)
    context.paths.extended_sources_mirrors_file.write_text(f"\n{MIRROR}\n{BASE}\n", "utf-8")
    config = load_sources_config(context)
    assert config is not None
    mirrors = load_mirror_urls(context, config)
    assert endpoint_order(config.sources["first"], mirrors) == (BASE, BACKUP, MIRROR)


def test_local_selectors_are_deep_merged(context: RuntimeContext) -> None:
    _write_config(context, BASE)
    local = "adapters:\n  portal:\n    search_input: '#q'\n  fresh:\n    search_input: x\n"
    context.paths.selectors_local_file.write_text(local, encoding="utf-8")
    merged = load_selector_mapping(context)
    portal = lookup_adapter(merged, "portal").selectors
    assert portal is not None
    assert (portal.search_input, portal.download_link) == ("#q", "a.pdf")
    missing = lookup_adapter(merged, "fresh").warning_message
    assert missing == "selectors.yaml: adapter fresh has no download_link"
    absent = lookup_adapter(merged, "ghost").warning_message
    assert absent == "selectors.yaml: adapter ghost not found"


def test_unconfigured_check_reads_no_selectors_and_starts_no_browser(
    context: RuntimeContext,
) -> None:
    _write_config(context, "https://<placeholder>.com")
    context.paths.selectors_manifest_file.write_text("adapters: [broken", encoding="utf-8")
    launcher = CountingLauncher(StatusPage({}))
    reports = check_source_endpoints(context, launcher)
    assert [report.status for report in reports] == ["skipped_unconfigured"]
    assert launcher.launches == 0


def test_health_rotates_on_error_status(context: RuntimeContext) -> None:
    _write_config(context, BASE)
    launcher = CountingLauncher(StatusPage({BASE: 503, BACKUP: 200}))
    report = check_source_endpoints(context, launcher)[0]
    assert (report.status, report.active_url) == ("rotated_healthy", BACKUP)
    assert report.warning_message == ENDPOINT_WARNING


def test_health_reports_healthy_and_degraded(context: RuntimeContext) -> None:
    _write_config(context, BASE)
    healthy = check_source_endpoints(context, CountingLauncher(StatusPage({BASE: 200})))[0]
    assert (healthy.status, healthy.http_status) == ("healthy", 200)
    degraded = check_source_endpoints(context, CountingLauncher(StatusPage({})))[0]
    assert degraded.status == "degraded_unavailable"


def test_invalid_selectors_are_never_opened(context: RuntimeContext) -> None:
    _write_config(context, BASE, adapter="missing")
    launcher = CountingLauncher(StatusPage({BASE: 200}))
    report = check_source_endpoints(context, launcher)[0]
    assert report.status == "invalid_selectors"
    assert report.warning_message == "selectors.yaml: adapter missing not found"
    assert launcher.launches == 0


def test_plans_start_at_active_url_and_drop_degraded(context: RuntimeContext) -> None:
    _write_config(context, BASE)
    config = load_sources_config(context)
    assert config is not None
    rotated = check_source_endpoints(context, CountingLauncher(StatusPage({BACKUP: 200})))
    assert build_plans(context, config, rotated)[0].urls == (BACKUP,)
    degraded = check_source_endpoints(context, CountingLauncher(StatusPage({})))
    assert build_plans(context, config, degraded) == ()


def test_install_runs_playwright_with_browsers_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], str]] = []

    def fake_run(
        command: list[str], *, env: dict[str, str], check: bool
    ) -> subprocess.CompletedProcess[bytes]:
        assert check is False
        calls.append((command, env["PLAYWRIGHT_BROWSERS_PATH"]))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = browser_install.install_chromium(tmp_path / "browsers")
    assert report.ok
    assert calls[0][0][-3:] == ["playwright", "install", "chromium"]
    assert calls[0][1] == str(tmp_path / "browsers")


def test_source_has_no_web_addresses() -> None:
    package_dir = Path(browser_install.__file__).resolve().parent
    assert count_web_addresses(package_dir) == 0
