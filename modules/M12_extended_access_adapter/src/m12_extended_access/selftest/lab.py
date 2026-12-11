import dataclasses
import json
import threading
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import override

from pydantic import BaseModel

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, ExecutionMode, JsonValue
from m11_staging_guard.contracts import AcquisitionTarget, DestinationPolicy, DownloadLimits
from m12_extended_access.access import ExtendedAccessAdapter
from m12_extended_access.assembly import assemble_adapter
from m12_extended_access.contracts import (
    EndpointHealthReport,
    HandoffDecision,
    HandoffNotice,
    OperatorHandoff,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage
from m12_extended_access.health import check_source_endpoints
from m12_extended_access.playwright_driver import PlaywrightLauncher
from m12_extended_access.selftest.server import TEST_DOI, TEST_ISBN, PortalTestServer

LAB_FOLDER: str = ".m12-lab"
PAGE_TIMEOUT_SECONDS: int = 5
HANDOFF_TIMEOUT_SECONDS: int = 3
LAB_USER_AGENT: str = "RAG-Forge/1.0 (m12-selftest)"


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str
    passed: bool
    expected: str | None = None
    actual: str | None = None


@dataclass(frozen=True)
class SourceSpec:
    name: str
    adapter: str
    base_url: str
    fallback_urls: tuple[str, ...] = ()
    identifiers: tuple[str, ...] = ("doi",)


class LabLauncher(BrowserLauncher):
    def __init__(self, inner: BrowserLauncher) -> None:
        self._inner = inner
        self.launches: int = 0
        self.headless_requests: list[bool] = []

    @override
    def launch(self, *, headless: bool) -> AbstractContextManager[BrowserPage]:
        self.launches += 1
        self.headless_requests.append(headless)
        return self._inner.launch(headless=True)


class RecordingHandoff(OperatorHandoff):
    def __init__(self) -> None:
        self.calls: int = 0

    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        self.calls += 1
        return HandoffDecision(action="skip")


class SilentOperatorHandoff(OperatorHandoff):
    def __init__(self) -> None:
        self.notices: list[HandoffNotice] = []
        self._never_answered = threading.Event()

    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        self.notices.append(notice)
        if self._never_answered.wait(timeout=notice.timeout_seconds):
            return HandoffDecision(action="done")
        return HandoffDecision(action="timed_out")


@dataclass(frozen=True)
class M12Lab:
    context: RuntimeContext
    server: PortalTestServer

    def launcher(self) -> LabLauncher:
        browsers_dir = self.context.paths.browsers_dir
        return LabLauncher(PlaywrightLauncher(browsers_dir, float(PAGE_TIMEOUT_SECONDS)))

    def scenario(
        self,
        name: str,
        sources: tuple[SourceSpec, ...],
        local_selectors: dict[str, JsonValue] | None = None,
    ) -> RuntimeContext:
        root = (self.context.paths.repo_root / LAB_FOLDER / name).resolve()
        config_dir = root / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        base_selectors = self.context.paths.selectors_manifest_file.read_text(encoding="utf-8")
        (config_dir / "selectors.yaml").write_text(base_selectors, encoding="utf-8")
        if local_selectors is not None:
            local_text = json.dumps(local_selectors, indent=2)
            (config_dir / "selectors.local.yaml").write_text(local_text, encoding="utf-8")
        config_text = json.dumps(sources_config(sources), indent=2)
        (config_dir / "extended_sources_config.yaml").write_text(config_text, encoding="utf-8")
        return scenario_context(self.context, root)

    def adapter(
        self,
        scenario: RuntimeContext,
        handoff: OperatorHandoff,
        execution_mode: ExecutionMode,
    ) -> tuple[ExtendedAccessAdapter, tuple[EndpointHealthReport, ...], LabLauncher]:
        launcher = self.launcher()
        health = check_source_endpoints(scenario, launcher)
        adapter = assemble_adapter(scenario, handoff, execution_mode, health, launcher)
        return adapter, health, launcher

    def policy(self) -> DestinationPolicy:
        return DestinationPolicy(
            user_agent=LAB_USER_AGENT, allowed_loopback_ports=(self.server.port,)
        )


def scenario_context(context: RuntimeContext, root: Path) -> RuntimeContext:
    config_dir = root / "config"
    paths = dataclasses.replace(
        context.paths,
        repo_root=root,
        config_dir=config_dir,
        extended_sources_config_file=config_dir / "extended_sources_config.yaml",
        extended_sources_mirrors_file=config_dir / "extended_sources_mirrors.txt",
        selectors_manifest_file=config_dir / "selectors.yaml",
        selectors_local_file=config_dir / "selectors.local.yaml",
    )
    return dataclasses.replace(context, paths=paths)


def sources_config(sources: tuple[SourceSpec, ...]) -> dict[str, JsonValue]:
    entries: dict[str, JsonValue] = {
        spec.name: {
            "enabled": True,
            "adapter": spec.adapter,
            "base_url": spec.base_url,
            "fallback_urls": list(spec.fallback_urls),
            "supported_identifiers": list(spec.identifiers),
        }
        for spec in sources
    }
    return {
        "schema_version": "1.0",
        "enabled": True,
        "request_delay_seconds": {"min": 0.0, "max": 0.1},
        "health_check_timeout_seconds": PAGE_TIMEOUT_SECONDS,
        "human_handoff_timeout_seconds": HANDOFF_TIMEOUT_SECONDS,
        "sources": entries,
    }


def doi_target(suffix: str = "a") -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"doi:{TEST_DOI}-{suffix}"),
        source_kind="academic_paper",
        title=f"M12 test paper {suffix}",
        doi=TEST_DOI,
    )


def isbn_target() -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"isbn:{TEST_ISBN}"),
        source_kind="book",
        title="M12 test book behind a sign-in page",
        isbn=TEST_ISBN,
    )


def lab_limits() -> DownloadLimits:
    return DownloadLimits(max_bytes=1048576, timeout_seconds=10.0, max_attempts=1)
