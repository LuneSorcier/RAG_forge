from collections.abc import Callable, Mapping
from typing import override

from m02_runtime.contracts import ExecutionMode, JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    OpenAccessLocator,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m11_staging_guard.contracts import AcquisitionTarget, ExtendedAccessPort, ExtendedFetchResult
from m15_pipeline.contracts import OperatorDecision, OperatorNotice
from m15_pipeline.demo.content import DemoSource
from m15_pipeline.demo.server import demo_url

DEMO_PROVIDER_NAME: str = "demo-kit"
DEMO_AUTHOR: str = "RAG Forge Demo Kit"
DEMO_YEAR: int = 2026
DEMO_LICENSE: str = "CC BY 4.0"
NO_NETWORK_MESSAGE: str = "The demo kit makes no web requests"
SIGN_IN_PAGE_NAME: str = "sign-in.html"
SIGN_IN_INSTRUCTION: str = "Sign in on the demo page, then choose Done to continue the build"
HANDOFF_TIMEOUT_SECONDS: int = 300

type OperatorGate = Callable[[OperatorNotice], OperatorDecision]


def demo_candidate(source: DemoSource, port: int) -> DiscoveredCandidate:
    links = (demo_url(port, source.file_name),) if source.open_link else ()
    return DiscoveredCandidate(
        provider_name=DEMO_PROVIDER_NAME,
        provider_priority_rank=1,
        source_kind="academic_paper",
        title=source.title,
        authors=(DEMO_AUTHOR,),
        publication_year=DEMO_YEAR,
        doi=source.doi,
        isbn=None,
        arxiv_id=None,
        landing_url=f"https://doi.org/{source.doi}",
        open_download_urls=links,
        abstract_or_snippet=source.snippet,
        license_label=DEMO_LICENSE,
        language="en",
        language_from_record=True,
    )


class DemoHarvestProvider(HarvestProvider):
    def __init__(self, candidates: tuple[DiscoveredCandidate, ...]) -> None:
        self._candidates = candidates

    @property
    @override
    def name(self) -> str:
        return DEMO_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return 1

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        _ = (query, http)
        return self._candidates


class DemoLocator(OpenAccessLocator):
    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = (doi, http)
        return ()


class DemoHttpClient(PoliteHttpClient):
    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(NO_NETWORK_MESSAGE)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        raise ProviderResponseInvalid(NO_NETWORK_MESSAGE)

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(NO_NETWORK_MESSAGE)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(NO_NETWORK_MESSAGE)


class DemoExtendedAccess(ExtendedAccessPort):
    def __init__(
        self, gated: DemoSource, port: int, mode: ExecutionMode, operator: OperatorGate
    ) -> None:
        self._gated = gated
        self._port = port
        self._mode = mode
        self._operator = operator

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        if target.doi != self._gated.doi:
            return ExtendedFetchResult(status="unavailable", detail="No demo route for this source")
        if self._mode == "full_auto":
            return ExtendedFetchResult(status="handoff_deferred", detail="Needs the operator")
        return self._after_operator(self._operator(self._notice(target)))

    def _after_operator(self, decision: OperatorDecision) -> ExtendedFetchResult:
        if decision.action == "done":
            return ExtendedFetchResult(
                status="resolved_url",
                resolved_url=demo_url(self._port, self._gated.file_name),
                request_headers=(("Referer", demo_url(self._port, SIGN_IN_PAGE_NAME)),),
                detail="The operator signed in",
            )
        if decision.action == "skip":
            return ExtendedFetchResult(status="unavailable", detail="The operator skipped it")
        return ExtendedFetchResult(status="handoff_deferred", detail="No answer in time")

    def _notice(self, target: AcquisitionTarget) -> OperatorNotice:
        return OperatorNotice(
            handoff_id=f"demo-{self._gated.number}",
            title=target.title,
            page_url=demo_url(self._port, SIGN_IN_PAGE_NAME),
            instruction=SIGN_IN_INSTRUCTION,
            timeout_seconds=HANDOFF_TIMEOUT_SECONDS,
        )
