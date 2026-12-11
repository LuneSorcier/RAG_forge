from pathlib import Path
from typing import TYPE_CHECKING

from m12_extended_access.assembly import assemble_adapter
from m12_extended_access.config_loading import extended_access_configured
from m12_extended_access.contracts import ENDPOINT_WARNING
from m12_extended_access.health import check_source_endpoints
from m12_extended_access.selftest.lab import (
    M12Lab,
    RecordingHandoff,
    SelfTestCheck,
    SourceSpec,
    doi_target,
    scenario_context,
)

if TYPE_CHECKING:
    from m02_runtime.contracts import JsonValue

SENTENCE_UNCONFIGURED: str = (
    "With no endpoint address filled in, the step is skipped as not configured, "
    "no browser starts and no selector file is read"
)
SENTENCE_ROTATION: str = (
    'An endpoint answering 503 gives the warning "Check config/extended_sources_config.yaml" '
    "and switches to the backup address"
)
SENTENCE_NO_DOWNLOAD_LINK: str = (
    "A selector block without a download link is refused with "
    '"selectors.yaml: adapter test_pattern has no download_link"'
)
SENTENCE_NO_ADDRESSES: str = "The module's code contains 0 web addresses"
NO_DOWNLOAD_LINK_WARNING: str = "selectors.yaml: adapter test_pattern has no download_link"
UNREADABLE_SELECTORS: str = "adapters: [unclosed\n  - :"
WEB_SCHEMES: tuple[str, ...] = ("http", "https")


def check_unconfigured(lab: M12Lab) -> SelfTestCheck:
    root = lab.context.paths.repo_root
    scenario_root = (root / ".m12-lab" / "unconfigured").resolve()
    config_dir = scenario_root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    shipped = lab.context.paths.extended_sources_config_file.read_text(encoding="utf-8")
    (config_dir / "extended_sources_config.yaml").write_text(shipped, encoding="utf-8")
    (config_dir / "selectors.yaml").write_text(UNREADABLE_SELECTORS, encoding="utf-8")
    scenario = scenario_context(lab.context, scenario_root)
    launcher = lab.launcher()
    configured = extended_access_configured(scenario)
    reports = check_source_endpoints(scenario, launcher)
    adapter = assemble_adapter(scenario, RecordingHandoff(), "full_auto", reports, launcher)
    result = adapter.find(doi_target("unconfigured"))
    statuses = sorted({report.status for report in reports})
    passed = (
        not configured
        and statuses == ["skipped_unconfigured"]
        and result.status == "skipped_unconfigured"
        and launcher.launches == 0
    )
    actual = f"configured={configured} statuses={statuses} find={result.status} "
    return SelfTestCheck(
        sentence=SENTENCE_UNCONFIGURED,
        passed=passed,
        expected="skipped_unconfigured, 0 browser launches, selectors untouched",
        actual=actual + f"launches={launcher.launches}",
    )


def check_rotation(lab: M12Lab) -> SelfTestCheck:
    backup = lab.server.url("/portal")
    spec = SourceSpec("rotating", "academic_portal", lab.server.url("/down"), (backup,))
    scenario = lab.scenario("rotation", (spec,))
    reports = check_source_endpoints(scenario, lab.launcher())
    report = reports[0]
    passed = (
        report.status == "rotated_healthy"
        and report.active_url == backup
        and report.warning_message == ENDPOINT_WARNING
        and lab.server.hits("/down") >= 1
    )
    return SelfTestCheck(
        sentence=SENTENCE_ROTATION,
        passed=passed,
        expected=f"rotated_healthy at {backup} with warning {ENDPOINT_WARNING}",
        actual=f"{report.status} at {report.active_url} with warning {report.warning_message}",
    )


def check_missing_download_link(lab: M12Lab) -> SelfTestCheck:
    spec = SourceSpec("broken", "test_pattern", lab.server.url("/broken-pattern"))
    local: dict[str, JsonValue] = {
        "adapters": {"test_pattern": {"search_input": "input[name='q']"}}
    }
    scenario = lab.scenario("missing-download-link", (spec,), local)
    launcher = lab.launcher()
    report = check_source_endpoints(scenario, launcher)[0]
    passed = (
        report.status == "invalid_selectors"
        and report.warning_message == NO_DOWNLOAD_LINK_WARNING
        and launcher.launches == 0
        and lab.server.hits("/broken-pattern") == 0
    )
    return SelfTestCheck(
        sentence=SENTENCE_NO_DOWNLOAD_LINK,
        passed=passed,
        expected=f"invalid_selectors with {NO_DOWNLOAD_LINK_WARNING}",
        actual=f"{report.status} with {report.warning_message}, launches={launcher.launches}",
    )


def count_web_addresses(package_dir: Path) -> int:
    markers = tuple(f"{scheme}://" for scheme in WEB_SCHEMES)
    total = 0
    for source_file in sorted(package_dir.rglob("*.py")):
        text = source_file.read_text(encoding="utf-8")
        total += sum(text.count(marker) for marker in markers)
    return total


def check_no_addresses(lab: M12Lab) -> SelfTestCheck:
    package_dir = Path(__file__).resolve().parents[1]
    found = count_web_addresses(package_dir)
    lab.context.logger.event("M12", "INFO", "address_scan", {"found": found})
    return SelfTestCheck(
        sentence=SENTENCE_NO_ADDRESSES,
        passed=found == 0,
        expected="0",
        actual=str(found),
    )
