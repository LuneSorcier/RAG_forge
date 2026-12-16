import secrets
from collections import Counter
from dataclasses import dataclass
from typing import override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ExecutionMode
from m11_staging_guard.contracts import AcquisitionTarget, ExtendedAccessPort, ExtendedFetchResult
from m12_extended_access.config_loading import identifiers_for
from m12_extended_access.contracts import (
    MAX_CONSECUTIVE_FAILURES,
    MODULE_ID,
    AdapterSelectors,
    ExtendedSourceEntry,
    HandoffNotice,
    OperatorHandoff,
    RequestDelayRange,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError
from m12_extended_access.engine import StepEngine, StepRequest

MAX_HANDOFF_ROUNDS: int = 3
MIN_REDACTED_COOKIE_LEN: int = 6
FALLBACK_SELECTOR_KEYS: frozenset[str] = frozenset(
    {"result_items", "mirror_links", "download_link"}
)
HANDOFF_INSTRUCTION: str = (
    "Sign in or complete the check in the visible browser window, then answer done"
)


@dataclass(frozen=True)
class SourcePlan:
    name: str
    entry: ExtendedSourceEntry
    selectors: AdapterSelectors
    urls: tuple[str, ...]


@dataclass(frozen=True)
class AccessSettings:
    execution_mode: ExecutionMode
    delay: RequestDelayRange
    handoff_timeout_seconds: int
    configured: bool = False


def _result(status: str, detail: str) -> ExtendedFetchResult:
    if status == "handoff_deferred":
        return ExtendedFetchResult(status="handoff_deferred", detail=detail)
    if status == "error":
        return ExtendedFetchResult(status="error", detail=detail)
    if status == "skipped_unconfigured":
        return ExtendedFetchResult(status="skipped_unconfigured", detail=detail)
    return ExtendedFetchResult(status="unavailable", detail=detail)


def _challenged(page: BrowserPage, indicators: tuple[str, ...]) -> bool:
    return any(page.has_match(selector) for selector in indicators)


class ExtendedAccessAdapter(ExtendedAccessPort):
    def __init__(
        self,
        context: RuntimeContext,
        plans: tuple[SourcePlan, ...],
        settings: AccessSettings,
        handoff: OperatorHandoff,
        launcher: BrowserLauncher,
    ) -> None:
        self._context = context
        self._plans = plans
        self._settings = settings
        self._handoff = handoff
        self._launcher = launcher
        self._failures: Counter[str] = Counter()
        self._jitter = secrets.SystemRandom()

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        matching = [plan for plan in self._plans if identifiers_for(plan.entry, target)]
        refusal = self._refusal(matching)
        if refusal is not None:
            return refusal
        self._context.cancel.raise_if_cancelled()
        headless = self._settings.execution_mode == "full_auto"
        try:
            with self._launcher.launch(headless=headless) as page:
                result = self._try_sources(page, matching, target)
        except BrowserStepError as error:
            result = _result("error", str(error))
        for cookie in result.cookies:
            secret_value = cookie.value.get_secret_value()
            if len(secret_value) >= MIN_REDACTED_COOKIE_LEN:
                self._context.logger.redact_value(secret_value)
        self._log("extended_find", target, {"status": result.status})
        return result

    def _refusal(self, matching: list[SourcePlan]) -> ExtendedFetchResult | None:
        if not self._plans:
            return (
                _result("unavailable", "No healthy extended endpoints are available")
                if self._settings.configured
                else _result("skipped_unconfigured", "Extended access is not configured")
            )
        if not matching:
            return _result("unavailable", "No extended source supports this target")
        if not any(self._usable(url) for plan in matching for url in plan.urls):
            return _result("unavailable", "Every extended endpoint was skipped after failures")
        return None

    def _try_sources(
        self, page: BrowserPage, plans: list[SourcePlan], target: AcquisitionTarget
    ) -> ExtendedFetchResult:
        for plan in plans:
            self._context.cancel.raise_if_cancelled()
            result = self._try_source(page, plan, target)
            if result is not None:
                return result
        return _result("unavailable", "No extended endpoint found a download link")

    def _try_source(
        self, page: BrowserPage, plan: SourcePlan, target: AcquisitionTarget
    ) -> ExtendedFetchResult | None:
        identifiers = identifiers_for(plan.entry, target) or (target.title,)
        candidates = identifiers if plan.selectors.search_input is not None else identifiers[:1]
        indicators = plan.selectors.challenge_indicators
        engine = StepEngine(
            page, lambda current: self._gate(current, target, indicators), self._pause
        )
        for url in plan.urls:
            self._context.cancel.raise_if_cancelled()
            if not self._usable(url):
                continue
            result = self._try_url(engine, plan, url, candidates)
            if result is not None:
                return result
        return None

    def _try_url(
        self,
        engine: StepEngine,
        plan: SourcePlan,
        url: str,
        identifiers: tuple[str, ...],
    ) -> ExtendedFetchResult | None:
        last_error: BrowserStepError | None = None
        for index, identifier in enumerate(identifiers):
            self._context.cancel.raise_if_cancelled()
            try:
                result = engine.run(StepRequest(plan.selectors, identifier, url))
            except BrowserStepError as error:
                last_error = error
                remaining = len(identifiers) - index - 1
                if error.selector_key in FALLBACK_SELECTOR_KEYS and remaining > 0:
                    self._context.logger.event(
                        MODULE_ID,
                        "INFO",
                        "identifier_fallback",
                        {
                            "source": plan.name,
                            "url": url,
                            "selector_key": error.selector_key,
                            "remaining": remaining,
                        },
                    )
                    continue
                break
            self._failures[url] = 0
            return result
        if last_error is not None:
            self._record_failure(url, plan.name, str(last_error))
        return None

    def _usable(self, url: str) -> bool:
        return self._failures[url] < MAX_CONSECUTIVE_FAILURES

    def _record_failure(self, url: str, source_name: str, reason: str) -> None:
        self._failures[url] += 1
        count = self._failures[url]
        payload: dict[str, str | int] = {
            "source": source_name,
            "url": url,
            "failures": count,
            "reason": reason,
        }
        self._context.logger.event(MODULE_ID, "WARNING", "endpoint_failure", payload)
        if count >= MAX_CONSECUTIVE_FAILURES:
            self._context.logger.event(MODULE_ID, "WARNING", "endpoint_skipped", payload)

    def _gate(
        self, page: BrowserPage, target: AcquisitionTarget, indicators: tuple[str, ...]
    ) -> ExtendedFetchResult | None:
        for _ in range(MAX_HANDOFF_ROUNDS):
            if not _challenged(page, indicators):
                return None
            stop = self._handle_challenge(page, target)
            if stop is not None:
                return stop
        still_blocked = _challenged(page, indicators)
        return (
            _result("handoff_deferred", "The page still needs the operator")
            if still_blocked
            else None
        )

    def _handle_challenge(
        self, page: BrowserPage, target: AcquisitionTarget
    ) -> ExtendedFetchResult | None:
        if self._settings.execution_mode == "full_auto":
            self._log("handoff_deferred", target, {"page_url": page.current_url()})
            return _result("handoff_deferred", "The page needs the operator; deferred")
        decision = self._handoff.request(self._notice(page, target))
        self._log("handoff_answered", target, {"action": decision.action})
        if decision.action == "skip":
            return _result("unavailable", "The operator skipped this source")
        if decision.action == "timed_out":
            return _result("handoff_deferred", "The operator did not answer in time")
        return None

    def _notice(self, page: BrowserPage, target: AcquisitionTarget) -> HandoffNotice:
        return HandoffNotice(
            handoff_id=secrets.token_hex(8),
            canonical_id=target.canonical_id,
            title=target.title,
            page_url=page.current_url(),
            instruction=HANDOFF_INSTRUCTION,
            timeout_seconds=self._settings.handoff_timeout_seconds,
        )

    def _pause(self) -> None:
        delay = self._settings.delay
        low, high = sorted((delay.min, delay.max))
        self._context.cancel.raise_if_cancelled()
        self._context.clock.sleep(self._jitter.uniform(low, high))

    def _log(self, event: str, target: AcquisitionTarget, extra: dict[str, str]) -> None:
        payload: dict[str, str | int | float | bool | None] = {
            "canonical_id": str(target.canonical_id),
            **extra,
        }
        self._context.logger.event(MODULE_ID, "INFO", event, payload)
