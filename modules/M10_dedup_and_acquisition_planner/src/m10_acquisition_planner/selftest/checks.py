from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from m02_runtime.api import RuntimeContext
from m04_embeddings.api import FakeEmbeddingEngine
from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannerAdapters,
)
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.selftest.dataset import (
    DOI_ONLY_DOI,
    LOCATOR_PDF_URL,
    MAIN_SCORES,
    batch_of,
    research_brief,
)
from m10_acquisition_planner.selftest.fakes import (
    MappedOpenAccessLocator,
    OfflineHttpClient,
    TitleScoringLlm,
)
from m10_acquisition_planner.selftest.recordings import main_recordings


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class PlanRun:
    plan: AcquisitionPlan
    llm: TitleScoringLlm
    locator: MappedOpenAccessLocator


def run_planner(
    context: RuntimeContext,
    candidates: tuple[DiscoveredCandidate, ...],
    llm: TitleScoringLlm,
) -> PlanRun:
    locator = MappedOpenAccessLocator({DOI_ONLY_DOI: (LOCATOR_PDF_URL,)})
    adapters = PlannerAdapters(
        llm=llm, engine=FakeEmbeddingEngine(), locator=locator, http=OfflineHttpClient()
    )
    request = AcquisitionPlanRequest(
        brief=research_brief(), harvest_batch=batch_of(candidates), excluded_canonical_ids=()
    )
    return PlanRun(plan=build_plan(context, request, adapters), llm=llm, locator=locator)


def run_main_plan(context: RuntimeContext) -> PlanRun:
    return run_planner(context, main_recordings(), TitleScoringLlm(MAIN_SCORES))


def outcome(sentence: str, *, passed: bool, expected: str, actual: str) -> SelfTestCheck:
    return SelfTestCheck(sentence=sentence, passed=passed, expected=expected, actual=actual)


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (ValidationError, ValueError, LookupError, TypeError, RuntimeError, OSError) as error:
        return outcome(
            sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )
