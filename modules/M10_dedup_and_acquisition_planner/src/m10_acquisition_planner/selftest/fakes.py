import re
from collections.abc import Mapping
from typing import override

from pydantic import BaseModel

from m02_runtime.contracts import JsonValue
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmUnavailable,
)
from m06_harvest_core.contracts import OpenAccessLocator, PoliteHttpClient, ProviderResponseInvalid
from m10_acquisition_planner.contracts import UNTRUSTED_OPEN_TAG

FAKE_SCORER_MODEL: str = "fake-title-scorer"
DEFAULT_FAKE_SCORE: float = 0.7
CANDIDATE_TITLE_PATTERN: re.Pattern[str] = re.compile(
    rf"Candidate (\d+):\n{re.escape(UNTRUSTED_OPEN_TAG)}\nTitle: (.*)\n"
)
OFFLINE_MESSAGE: str = "the self-test never calls the network"


class TitleScoringLlm(LlmGateway):
    def __init__(self, scores_by_title: Mapping[str, float], *, reachable: bool = True) -> None:
        self._scores_by_title = dict(scores_by_title)
        self._reachable = reachable
        self._prompts: list[CompletionRequest] = []

    @property
    def recorded_prompts(self) -> tuple[CompletionRequest, ...]:
        return tuple(self._prompts)

    @override
    def complete[T: BaseModel](
        self,
        request: CompletionRequest,
        response_model: type[T],
    ) -> CompletionResult[T]:
        if not self._reachable:
            raise LlmUnavailable.unreachable()
        self._prompts.append(request)
        scores: list[JsonValue] = [
            {
                "number": int(number),
                "score": self._scores_by_title.get(title, DEFAULT_FAKE_SCORE),
                "rationale": f"Relevance judged from the title {title!r}",
            }
            for number, title in CANDIDATE_TITLE_PATTERN.findall(request.user_prompt)
        ]
        value = response_model.model_validate({"scores": scores})
        return CompletionResult(value=value, model=FAKE_SCORER_MODEL, attempts_used=1)

    @override
    def ping(self) -> bool:
        return self._reachable


class MappedOpenAccessLocator(OpenAccessLocator):
    def __init__(self, links_by_doi: Mapping[str, tuple[str, ...]]) -> None:
        self._links_by_doi = dict(links_by_doi)
        self._looked_up: list[str] = []

    @property
    def looked_up(self) -> tuple[str, ...]:
        return tuple(self._looked_up)

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = http
        self._looked_up.append(doi)
        return self._links_by_doi.get(doi, ())


class OfflineHttpClient(PoliteHttpClient):
    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(OFFLINE_MESSAGE)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        raise ProviderResponseInvalid(OFFLINE_MESSAGE)

    @override
    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(OFFLINE_MESSAGE)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(OFFLINE_MESSAGE)
