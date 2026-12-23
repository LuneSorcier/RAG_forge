import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import Cancelled, JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    LanguageQueries,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderTimeout,
)
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall

BOOK_FILTER: str = "type:book|monograph"
CITATION_SORT: str = "cited_by_count:desc"


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _openalex(context: RuntimeContext) -> HarvestProvider:
    return next(item for item in scholarly_providers(context) if item.name == "openalex")


def _work(
    work_id: str,
    title: str,
    work_type: str,
    language: str | None = "en",
) -> dict[str, JsonValue]:
    return {
        "id": f"https://openalex.org/{work_id}",
        "doi": f"https://doi.org/10.5555/{work_id.lower()}",
        "display_name": title,
        "type": work_type,
        "publication_year": 2018,
        "language": language,
        "authorships": [{"author": {"display_name": "Ted J. Rau"}}],
    }


def test_openalex_emits_book_source_kind_for_book_and_monograph(
    context: RuntimeContext,
) -> None:
    provider = _openalex(context)
    assert provider.source_kinds == ("academic_paper", "book")
    payload: JsonValue = {
        "results": [
            _work("W1", "Many Voices One Song", "book"),
            _work("W2", "Sociocracy Monograph", "monograph"),
            _work("W3", "Consent Governance Study", "article"),
        ]
    }
    query = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("sociocracy",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=5,
    )
    batch = run_harvest(
        context, query, (provider,), FakeHttpClient(json_responder=lambda _: payload)
    )
    assert [(item.title, item.source_kind) for item in batch.candidates] == [
        ("Many Voices One Song", "book"),
        ("Sociocracy Monograph", "book"),
        ("Consent Governance Study", "academic_paper"),
    ]


def _sociocracy_book_pass_query() -> HarvestQuery:
    return HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("sociocracy governance",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        mandatory_anchors=("Sociocracy",),
        canonical_work_queries=("Many Voices One Song Ted J. Rau", "sociocracy"),
        max_candidates_per_provider_language=5,
    )


def test_openalex_runs_cited_book_pass_on_anchors_and_canonical_works(
    context: RuntimeContext,
) -> None:
    write_section(context, "harvest", HarvestSettings(contact_email="research@uni.example"))
    provider = _openalex(context)

    def respond(call: HttpCall) -> JsonValue:
        if call.params.get("filter") == BOOK_FILTER:
            term = call.params["search"]
            lang = "nl" if term == "Sociocracy" else None
            return {"results": [_work("WBOOK", f"Book: {term}", "monograph", language=lang)]}
        return {"results": [_work("WART", "Academic Paper", "article")]}

    http = FakeHttpClient(json_responder=respond)
    batch = run_harvest(context, _sociocracy_book_pass_query(), (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    book_calls = [call for call in http.calls if call.params.get("filter") == BOOK_FILTER]
    assert [call.params["search"] for call in book_calls] == [
        "Sociocracy",
        "Many Voices One Song Ted J. Rau",
    ]
    assert all(call.params.get("sort") == CITATION_SORT for call in book_calls)
    assert all(call.secret_params == {"mailto": "research@uni.example"} for call in book_calls)
    found = [
        (item.title, item.source_kind, item.language, item.language_from_record)
        for item in batch.candidates
    ]
    assert found == [
        ("Academic Paper", "academic_paper", "en", True),
        ("Book: Sociocracy", "book", "nl", True),
        ("Book: Many Voices One Song Ted J. Rau", "book", None, False),
    ]


def test_openalex_book_pass_isolates_failures(
    context: RuntimeContext,
) -> None:
    provider = _openalex(context)

    def respond(call: HttpCall) -> JsonValue:
        if call.params.get("filter") == "language:en":
            raise ProviderHttpError(503, call.url)
        if call.params["search"] == "Broken Book":
            raise ProviderTimeout("slow")
        return {"results": [_work("WOK", "We the People", "book")]}

    query = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("sociocracy",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        mandatory_anchors=("Broken Book",),
        canonical_work_queries=("We the People John Buck",),
        max_candidates_per_provider_language=5,
    )
    batch = run_harvest(context, query, (provider,), FakeHttpClient(json_responder=respond))
    assert batch.provider_statuses[0].status == "ok"
    assert [(item.title, item.source_kind) for item in batch.candidates] == [
        ("We the People", "book")
    ]
    records = [
        json.loads(line)
        for line in context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    warnings = [item["payload"] for item in records if item["event"] == "provider_term_failed"]
    assert len(warnings) == 2


def test_openalex_book_pass_never_swallows_cancellation(context: RuntimeContext) -> None:
    provider = _openalex(context)

    def raise_cancel(_call: HttpCall) -> JsonValue:
        raise Cancelled("stop")

    book_only = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(),
        canonical_work_queries=("Many Voices One Song",),
        max_candidates_per_provider_language=5,
    )
    with pytest.raises(Cancelled):
        provider.search(book_only, FakeHttpClient(json_responder=raise_cancel))


def test_openalex_book_pass_total_failure_raises_last_error(context: RuntimeContext) -> None:
    provider = _openalex(context)
    last_error = ProviderRateLimited("429 on book pass")

    def respond(_call: HttpCall) -> JsonValue:
        raise last_error

    query = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(),
        mandatory_anchors=("Sociocracy",),
        max_candidates_per_provider_language=5,
    )
    with pytest.raises(ProviderRateLimited) as caught:
        provider.search(query, FakeHttpClient(json_responder=respond))
    assert caught.value is last_error
