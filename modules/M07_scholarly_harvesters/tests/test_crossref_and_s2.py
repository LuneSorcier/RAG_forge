from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import open_runtime, write_secret, write_section
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    LanguageQueries,
)
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient


def _provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    pytest.fail(f"Missing provider {name}")


def _query(limit: int = 10) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="hybrid-rag",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("hybrid retrieval",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def _crossref_sample_payload() -> JsonValue:
    return {
        "status": "ok",
        "message": {
            "items": [
                {
                    "DOI": "10.1145/3539618.3591700",
                    "URL": "https://doi.org/10.1145/3539618.3591700",
                    "title": ["Dense &amp; Sparse Retrieval"],
                    "author": [
                        {"given": "Ada", "family": "Lovelace"},
                        {"name": "Information Retrieval Lab"},
                    ],
                    "issued": {"date-parts": [[2024, 7, 12]]},
                    "language": "en",
                    "abstract": (
                        "<jats:p>Hybrid &amp; <jats:italic>dense</jats:italic> search.</jats:p>"
                    ),
                    "link": [
                        {"URL": "https://example.org/text.xml", "content-type": "application/xml"},
                        {"URL": "https://example.org/paper.pdf", "content-type": "application/pdf"},
                    ],
                    "license": [{"URL": "https://creativecommons.org/licenses/by/4.0/"}],
                }
            ]
        },
    }


def _s2_sample_payload() -> JsonValue:
    return {
        "total": 1,
        "data": [
            {
                "paperId": "abc123",
                "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP",
                "authors": [{"name": "Patrick Lewis"}, {"name": "Ethan Perez"}],
                "year": 2020,
                "externalIds": {"DOI": "10.48550/arXiv.2005.11401", "ArXiv": "2005.11401"},
                "url": "https://www.semanticscholar.org/paper/abc123",
                "openAccessPdf": {
                    "url": "https://arxiv.org/pdf/2005.11401.pdf",
                    "license": "CCBY",
                },
                "abstract": "We explore retrieval-augmented generation models.",
            }
        ],
    }


def test_crossref_parses_jats_abstract_links_and_polite_email(tmp_path: Path) -> None:
    payload = _crossref_sample_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="scholar@uni.example"))
        provider = _provider(scholarly_providers(context), "crossref")
        http = FakeHttpClient(json_responder=lambda _call: payload)
        batch = run_harvest(context, _query(), (provider,), http)

    assert batch.provider_statuses[0].status == "ok"
    candidate = batch.candidates[0]
    assert candidate.provider_name == "crossref"
    assert candidate.provider_priority_rank == 2
    assert candidate.title == "Dense & Sparse Retrieval"
    assert candidate.authors == ("Ada Lovelace", "Information Retrieval Lab")
    assert candidate.publication_year == 2024
    assert candidate.doi == "10.1145/3539618.3591700"
    assert candidate.abstract_or_snippet == "Hybrid & dense search."
    assert candidate.open_download_urls[0] == "https://example.org/paper.pdf"
    assert candidate.license_label == "https://creativecommons.org/licenses/by/4.0/"
    assert candidate.language == "en"
    assert candidate.language_from_record is True
    assert http.calls[0].secret_params == {"mailto": "scholar@uni.example"}


def test_semantic_scholar_key_header_ids_and_empty_total(tmp_path: Path) -> None:
    payload = _s2_sample_payload()
    test_secret = "s2-secret-value-999"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_secret(context, "RAG_FORGE_SEMANTIC_SCHOLAR_API_KEY", SecretStr(test_secret))
        provider = _provider(scholarly_providers(context), "semantic_scholar")
        http = FakeHttpClient(json_responder=lambda _call: payload)
        batch = run_harvest(context, _query(), (provider,), http)
        empty_http = FakeHttpClient(json_responder=lambda _call: {"total": 0})
        empty_batch = run_harvest(context, _query(), (provider,), empty_http)
        log_text = context.logger.log_file.read_text(encoding="utf-8")

    candidate = batch.candidates[0]
    assert candidate.provider_name == "semantic_scholar"
    assert candidate.provider_priority_rank == 3
    assert candidate.doi == "10.48550/arxiv.2005.11401"
    assert candidate.arxiv_id == "2005.11401"
    assert candidate.open_download_urls == ("https://arxiv.org/pdf/2005.11401.pdf",)
    assert candidate.license_label == "CCBY"
    assert candidate.language == "en"
    assert candidate.language_from_record is False
    assert http.calls[0].headers == {"x-api-key": test_secret}
    assert test_secret not in str(http.calls[0].params)
    assert test_secret not in log_text
    assert empty_batch.provider_statuses[0].status == "ok"
    assert empty_batch.candidates == ()
