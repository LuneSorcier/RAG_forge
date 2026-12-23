import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.providers_wikipedia import WikipediaProvider

type WikiAnswer = JsonValue | Exception

TH_URL: str = "https://th.wikipedia.org/w/api.php"
EN_URL: str = "https://en.wikipedia.org/w/api.php"


class EditionHttpClient(PoliteHttpClient):
    def __init__(self, answers: Mapping[str, WikiAnswer]) -> None:
        self._answers = answers
        self.searches: list[str] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.searches.append(params["srsearch"])
        answer = self._answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        return json.dumps(self.get_json(url, params))

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _kept_payload() -> JsonValue:
    return {"query": {"search": [{"title": "Sociocracy"}]}}


def _group(language: LanguageCode, *terms: str) -> LanguageQueries:
    return LanguageQueries(
        language=language, academic_queries=terms, book_queries=(), web_queries=()
    )


def _query(*groups: LanguageQueries) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="wiki", language_queries=groups, max_candidates_per_provider_language=5
    )


def _searches(context: RuntimeContext, language: LanguageCode, *terms: str) -> list[str]:
    http = EditionHttpClient({f"https://{language}.wikipedia.org/w/api.php": _kept_payload()})
    WikipediaProvider(context).search(_query(_group(language, *terms)), http)
    return http.searches


@pytest.mark.parametrize(
    ("answer", "error_class"),
    [
        ({"error": {"code": "internal"}}, "ProviderResponseInvalid"),
        ("junk", "ProviderResponseInvalid"),
        (ProviderHttpError(500, TH_URL), "ProviderHttpError"),
        (ProviderTimeout("slow"), "ProviderTimeout"),
        (ProviderRateLimited("busy"), "ProviderRateLimited"),
    ],
)
def test_damaged_thai_edition_keeps_english_results(
    context: RuntimeContext, answer: WikiAnswer, error_class: str
) -> None:
    http = EditionHttpClient({TH_URL: answer, EN_URL: _kept_payload()})
    query = _query(_group("th", "sociocracy"), _group("en", "sociocracy"))
    batch = run_harvest(context, query, (WikipediaProvider(context),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [(item.title, item.language) for item in batch.candidates] == [("Sociocracy", "en")]
    lines = context.logger.log_file.read_text(encoding="utf-8").splitlines()
    warnings = [
        (item["module_id"], item["level"], item["payload"])
        for item in (json.loads(line) for line in lines)
        if item["event"] == "provider_term_failed"
    ]
    payload = {"provider": "wikipedia", "language": "th", "error_class": error_class}
    assert warnings == [("M09", "WARNING", payload)]


def test_total_failure_raises_the_last_error(context: RuntimeContext) -> None:
    last_error = ProviderRateLimited("still answered 429")
    http = EditionHttpClient({TH_URL: ProviderTimeout("slow"), EN_URL: last_error})
    query = _query(_group("th", "sociocracy"), _group("en", "sociocracy"))
    provider = WikipediaProvider(context)
    with pytest.raises(ProviderRateLimited) as caught:
        provider.search(query, http)
    assert caught.value is last_error
    status = run_harvest(context, query, (provider,), http).provider_statuses[0]
    assert (status.status, status.message) == ("rate_limited", "still answered 429")


def test_cancellation_is_never_swallowed(context: RuntimeContext) -> None:
    http = EditionHttpClient({TH_URL: Cancelled("stop"), EN_URL: _kept_payload()})
    query = _query(_group("th", "sociocracy"), _group("en", "sociocracy"))
    with pytest.raises(Cancelled):
        WikipediaProvider(context).search(query, http)
    assert len(http.searches) == 1


@pytest.mark.parametrize(
    ("academic_query", "expected"),
    [
        ("Sociocracy", ["Sociocracy"]),
        ("theory of mind", ["theory of mind"]),
        ("sociocracy case studies", ["sociocracy"]),
        ("systematic literature review of sociocracy", ["sociocracy"]),
        ('"dynamic governance" implementation in European schools', ["dynamic governance"]),
        ('"peer review"', ["peer review"]),
        ("sociocracy in public sector organizations and schools", ["sociocracy"]),
        ("consent decision-making for self-managed nonprofit teams", ["consent decision-making"]),
        ("theory of mind in autistic preschool children", ["theory of mind"]),
        ("impact of sociocratic governance on employee engagement", ["sociocratic governance"]),
        (
            "sociocratic circle organization method empirical case studies",
            ["sociocratic circle organization method"],
        ),
        (
            "Sociocracy (dynamic governance, Many Voices One Song, Gerard Endenburg)",
            ["Sociocracy", "dynamic governance", "Many Voices One Song", "Gerard Endenburg"],
        ),
    ],
)
def test_academic_sentences_become_concise_concepts(
    context: RuntimeContext, academic_query: str, expected: list[str]
) -> None:
    assert _searches(context, "en", academic_query) == expected


def test_equivalent_concepts_are_asked_once(context: RuntimeContext) -> None:
    searches = _searches(
        context, "en", "Sociocracy", "sociocracy survey", '"sociocracy" review', "holacracy"
    )
    assert searches == ["Sociocracy", "holacracy"]


def test_native_language_sentences_are_shortened(context: RuntimeContext) -> None:
    portuguese = "governança sociocrática em organizações públicas brasileiras"
    assert _searches(context, "pt", portuguese) == ["governança sociocrática"]
    japanese = "\u793e\u4f1a\u6cbb\u7406\uff1a\u7d44\u7e54\u8a2d\u8a08\u3001\u5408\u610f"
    assert _searches(context, "ja", japanese) == [
        "\u793e\u4f1a\u6cbb\u7406",
        "\u7d44\u7e54\u8a2d\u8a08",
        "\u5408\u610f",
    ]


def test_every_query_is_represented_within_the_request_cap(context: RuntimeContext) -> None:
    searches = _searches(context, "en", "alpha, beta, gamma, delta, epsilon, zeta", "holacracy")
    assert searches == ["alpha", "holacracy", "beta", "gamma", "delta"]


def test_punctuation_only_queries_send_no_request(context: RuntimeContext) -> None:
    assert _searches(context, "en", "?!", "()") == []
