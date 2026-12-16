from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    LanguageQueries,
)
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall


def _provider_by_name(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for provider in providers:
        if provider.name == name:
            return provider
    pytest.fail(f"Missing provider {name}")


def _single_query(
    language: LanguageCode, queries: tuple[str, ...], limit: int = 10
) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="retrieval-augmented-generation",
        language_queries=(
            LanguageQueries(
                language=language,
                academic_queries=queries,
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def _openalex_en_payload() -> JsonValue:
    return {
        "results": [
            {
                "id": "https://openalex.org/W1001",
                "doi": "https://doi.org/10.18653/v1/2023.emnlp-main.495",
                "display_name": "Active Retrieval Augmented Generation",
                "publication_year": 2023,
                "language": "en",
                "authorships": [
                    {"author": {"display_name": "Zhengbao Jiang"}},
                    {"author": {"display_name": "Frank Xu"}},
                ],
                "primary_location": {
                    "landing_page_url": "https://aclanthology.org/2023.emnlp-main.495",
                    "pdf_url": "https://aclanthology.org/2023.emnlp-main.495.pdf",
                    "license": "cc-by",
                },
                "best_oa_location": {
                    "landing_page_url": "https://aclanthology.org/2023.emnlp-main.495",
                    "pdf_url": "https://aclanthology.org/2023.emnlp-main.495.pdf",
                    "license": "cc-by",
                },
                "open_access": {
                    "is_oa": True,
                    "oa_url": "https://aclanthology.org/2023.emnlp-main.495.pdf",
                },
                "abstract_inverted_index": {
                    "Retrieval": [0],
                    "improves": [1],
                    "generation": [2],
                    "accuracy.": [3],
                },
            }
        ]
    }


def test_openalex_english_and_polite_pool(tmp_path: Path) -> None:
    payload = _openalex_en_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="research@uni.example"))
        provider = _provider_by_name(scholarly_providers(context), "openalex")
        http = FakeHttpClient(json_responder=lambda _call: payload)
        batch = run_harvest(
            context, _single_query("en", ("retrieval augmented generation",)), (provider,), http
        )

    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 1
    candidate = batch.candidates[0]
    assert candidate.provider_name == "openalex"
    assert candidate.provider_priority_rank == 1
    assert candidate.source_kind == "academic_paper"
    assert candidate.title == "Active Retrieval Augmented Generation"
    assert candidate.authors == ("Zhengbao Jiang", "Frank Xu")
    assert candidate.publication_year == 2023
    assert candidate.doi == "10.18653/v1/2023.emnlp-main.495"
    assert candidate.landing_url == "https://aclanthology.org/2023.emnlp-main.495"
    assert candidate.open_download_urls == (
        "https://aclanthology.org/2023.emnlp-main.495.pdf",
        "https://aclanthology.org/2023.emnlp-main.495",
    )
    assert candidate.abstract_or_snippet == "Retrieval improves generation accuracy."
    assert candidate.license_label == "cc-by"
    assert candidate.language == "en"
    assert candidate.language_from_record is True
    assert http.calls[0].params["filter"] == "language:en"
    assert http.calls[0].secret_params == {"mailto": "research@uni.example"}


def test_openalex_japanese_filter_and_language_fallback_rules(tmp_path: Path) -> None:
    payload: JsonValue = {
        "results": [
            {
                "id": "https://openalex.org/W2001",
                "display_name": "情報検索の新潮流",
                "publication_year": 2022,
                "language": "ja",
                "authorships": [{"author": {"display_name": "山田 太郎"}}],
                "abstract_inverted_index": {"情報": [0], "検索": [1]},
            },
            {
                "id": "https://openalex.org/W2002",
                "display_name": "Missing Language Work",
                "publication_year": 2021,
                "language": None,
                "authorships": [],
            },
            {
                "id": "https://openalex.org/W2003",
                "display_name": "Swedish Language Work",
                "publication_year": 2020,
                "language": "sv",
                "authorships": [],
            },
        ]
    }
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider_by_name(scholarly_providers(context), "openalex")
        http = FakeHttpClient(json_responder=lambda _call: payload)
        batch = run_harvest(context, _single_query("ja", ("情報検索",)), (provider,), http)

    assert http.calls[0].params["filter"] == "language:ja"
    assert http.calls[0].secret_params == {}
    assert [item.language for item in batch.candidates] == ["ja", "ja", None]
    assert [item.language_from_record for item in batch.candidates] == [True, False, True]


def test_openalex_round_robin_and_malformed_payload(tmp_path: Path) -> None:
    def responder(call: HttpCall) -> JsonValue:
        term = call.params["search"]
        return {
            "results": [
                {"id": f"https://openalex.org/W-{term}-1", "display_name": f"{term} one"},
                {"id": f"https://openalex.org/W-{term}-2", "display_name": f"{term} two"},
            ]
        }

    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider_by_name(scholarly_providers(context), "openalex")
        http = FakeHttpClient(json_responder=responder)
        batch = run_harvest(
            context, _single_query("en", ("alpha", "beta"), limit=3), (provider,), http
        )
        bad_http = FakeHttpClient(json_responder=lambda _call: ["not-a-dict"])
        bad_batch = run_harvest(context, _single_query("en", ("alpha",)), (provider,), bad_http)

    assert [item.title for item in batch.candidates] == ["alpha one", "beta one", "alpha two"]
    assert bad_batch.provider_statuses[0].status == "error"
