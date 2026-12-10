import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import override

from m02_runtime.api import RuntimeContext, SystemClock, write_section
from m02_runtime.contracts import Clock, LanguageCode
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestBatch,
    HarvestQuery,
    HarvestSettings,
    LanguageQueries,
)
from m06_harvest_core.harvest import HARVEST_SECTION
from m06_harvest_core.polite_client import ClientParts, PoliteClient, build_user_agent
from m06_harvest_core.selftest.providers import LoopbackProvider, LoopbackProviderSpec
from m06_harvest_core.selftest.server import CannedAnswer, LoopbackServer, ServerHit
from m06_harvest_core.wire import HttpxWire, OutgoingRequest, RecordedResponse, Wire

BUSY_RETRY_AFTER_SECONDS: float = 1.0


def selftest_settings() -> HarvestSettings:
    return HarvestSettings(
        request_timeout_seconds=2.0,
        per_host_min_interval_seconds=0.0,
        max_retries=3,
        retry_after_cap_seconds=5.0,
    )


HANG_SECONDS: float = 3.5
RESULT_PATHS: frozenset[str] = frozenset({"/healthy-a", "/healthy-b", "/every", "/english"})


FIXED_ANSWERS: MappingProxyType[str, CannedAnswer] = MappingProxyType(
    {
        "/busy": CannedAnswer(
            429, '{"error": "busy"}', retry_after=f"{BUSY_RETRY_AFTER_SECONDS:g}"
        ),
        "/hang": CannedAnswer(200, '{"results": []}', delay_seconds=HANG_SECONDS),
        "/damaged": CannedAnswer(200, '{"results": [{"title": "cut off'),
    }
)


def route(hit: ServerHit) -> CannedAnswer:
    fixed = FIXED_ANSWERS.get(hit.path)
    if fixed is not None:
        return fixed
    if hit.path not in RESULT_PATHS:
        return CannedAnswer(404, '{"error": "unknown path"}')
    language = hit.query.get("lang", "")
    records = [
        {
            "title": f"{hit.path[1:]} result {number} ({language})",
            "url": f"https://papers.invalid{hit.path}/{language}/{number}",
            "snippet": hit.query.get("q", ""),
            "language": language,
        }
        for number in (1, 2)
    ]
    return CannedAnswer(200, json.dumps({"results": records}, ensure_ascii=False))


class ObservingWire(Wire):
    def __init__(self, inner: Wire) -> None:
        self._inner = inner
        self.sent_urls: list[str] = []

    @override
    def send(self, request: OutgoingRequest) -> RecordedResponse:
        self.sent_urls.append(request.url)
        return self._inner.send(request)


class RecordingClock(Clock):
    def __init__(self) -> None:
        self._system = SystemClock()
        self.sleeps: list[float] = []

    @override
    def now_utc(self) -> datetime:
        return self._system.now_utc()

    @override
    def monotonic(self) -> float:
        return self._system.monotonic()

    @override
    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self._system.sleep(seconds)


@dataclass
class SelfTestLab:
    context: RuntimeContext
    server: LoopbackServer
    transport: HttpxWire
    wire: ObservingWire
    settings: HarvestSettings
    test_key: str
    busy_runs: list[tuple[HarvestBatch, RecordingClock]]

    def client(self, mode: FixtureMode, clock: Clock | None = None) -> PoliteClient:
        parts = ClientParts(
            settings=self.settings,
            mode=mode,
            clock=clock or SystemClock(),
            wire=self.wire,
            logger=self.context.logger,
            cancel=self.context.cancel,
        )
        return PoliteClient(parts)

    def live_client(self, clock: Clock | None = None) -> PoliteClient:
        return self.client(FixtureMode(kind="live"), clock)

    def endpoint(self, path_name: str) -> str:
        return f"{self.server.base_url}/{path_name}"

    def simple_provider(self, path_name: str, rank: int) -> LoopbackProvider:
        spec = LoopbackProviderSpec(
            name=path_name, priority_rank=rank, endpoint=self.endpoint(path_name)
        )
        return LoopbackProvider(spec)

    @property
    def recordings_dir(self) -> Path:
        return self.context.paths.repo_root / ".m06-selftest-recordings"

    def close(self) -> None:
        self.server.stop()
        self.transport.close()


def harvest_query(languages: tuple[LanguageCode, ...]) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="m06-selftest",
        language_queries=tuple(
            LanguageQueries(
                language=language,
                academic_queries=(f"retrieval augmented generation {language}",),
                book_queries=(),
                web_queries=(),
            )
            for language in languages
        ),
        max_candidates_per_provider_language=5,
    )


def open_lab(context: RuntimeContext, test_key: str) -> SelfTestLab:
    write_section(context, HARVEST_SECTION, selftest_settings())
    settings = context.section(HARVEST_SECTION, HarvestSettings)
    server = LoopbackServer(route)
    server.start()
    user_agent = build_user_agent(settings.contact_email)
    transport = HttpxWire(settings.request_timeout_seconds, user_agent, trust_env=False)
    return SelfTestLab(
        context=context,
        server=server,
        transport=transport,
        wire=ObservingWire(transport),
        settings=settings,
        test_key=test_key,
        busy_runs=[],
    )
