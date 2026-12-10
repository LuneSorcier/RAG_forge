from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import open_runtime, write_secret
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import HarvestProvider, HarvestQuery, LanguageQueries
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient


def _provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    pytest.fail(f"Missing provider {name}")


def _query(limit: int = 10) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="open-research",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("retrieval augmented generation",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def _core_sample_payload() -> JsonValue:
    return {
        "totalHits": 1,
        "results": [
            {
                "id": 152480964,
                "title": "Open Corpus Indexing for RAG",
                "authors": [{"name": "Jane Doe"}, "John Smith"],
                "yearPublished": 2024,
                "doi": "10.26153/tsw/52804",
                "downloadUrl": "https://core.ac.uk/download/pdf/152480964.pdf",
                "sourceFulltextUrls": ["https://repo.example.org/152480964.pdf"],
                "links": [
                    {"type": "display", "url": "https://core.ac.uk/works/152480964"},
                    {"type": "download", "url": "https://core.ac.uk/download/pdf/152480964.pdf"},
                ],
                "abstract": "An open-access study of hybrid retrieval.",
                "language": {"code": "en", "name": "English"},
                "license": "CC-BY-4.0",
            }
        ],
    }


def _doaj_sample_payload() -> JsonValue:
    return {
        "total": 1,
        "results": [
            {
                "id": "doaj-rec-001",
                "bibjson": {
                    "title": "Multilingual Knowledge Retrieval",
                    "author": [{"name": "Maria Silva"}, {"name": "Carlos Souza"}],
                    "year": "2023",
                    "identifier": [
                        {"type": "pissn", "id": "1234-5678"},
                        {"type": "doi", "id": "10.1234/doaj.2023.01"},
                    ],
                    "link": [
                        {
                            "type": "fulltext",
                            "url": "https://journal.example.org/article/1",
                            "content_type": "HTML",
                        },
                        {
                            "type": "fulltext",
                            "url": "https://journal.example.org/article/1.pdf",
                            "content_type": "PDF",
                        },
                    ],
                    "abstract": "Open-access multilingual evaluation.",
                    "journal": {"title": "Open IR Journal", "language": ["PT"]},
                    "license": [{"type": "CC BY", "version": "4.0"}],
                },
            }
        ],
    }


def test_core_skipped_without_key_and_runs_with_bearer_header(tmp_path: Path) -> None:
    payload = _core_sample_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        unconfigured = _provider(scholarly_providers(context), "core")
        idle_http = FakeHttpClient(json_responder=lambda _call: payload)
        skipped_batch = run_harvest(context, _query(), (unconfigured,), idle_http)
        core_key = "core-secret-token-777"
        write_secret(context, "RAG_FORGE_CORE_API_KEY", SecretStr(core_key))
        configured = _provider(scholarly_providers(context), "core")
        active_http = FakeHttpClient(json_responder=lambda _call: payload)
        ok_batch = run_harvest(context, _query(), (configured,), active_http)
        log_text = context.logger.log_file.read_text(encoding="utf-8")

    assert skipped_batch.provider_statuses[0].status == "skipped_unconfigured"
    assert idle_http.calls == []
    assert ok_batch.provider_statuses[0].status == "ok"
    candidate = ok_batch.candidates[0]
    assert candidate.provider_name == "core"
    assert candidate.provider_priority_rank == 6
    assert candidate.authors == ("Jane Doe", "John Smith")
    assert candidate.publication_year == 2024
    assert candidate.doi == "10.26153/tsw/52804"
    assert candidate.landing_url == "https://core.ac.uk/works/152480964"
    assert candidate.open_download_urls == (
        "https://core.ac.uk/download/pdf/152480964.pdf",
        "https://repo.example.org/152480964.pdf",
    )
    assert candidate.language == "en"
    assert candidate.language_from_record is True
    assert active_http.calls[0].headers == {"Authorization": f"Bearer {core_key}"}
    assert core_key not in log_text


def test_doaj_parses_bibjson_and_journal_language_fallback(tmp_path: Path) -> None:
    payload = _doaj_sample_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "doaj")
        http = FakeHttpClient(json_responder=lambda _call: payload)
        batch = run_harvest(context, _query(), (provider,), http)

    assert batch.provider_statuses[0].status == "ok"
    candidate = batch.candidates[0]
    assert candidate.provider_name == "doaj"
    assert candidate.provider_priority_rank == 7
    assert candidate.publication_year == 2023
    assert candidate.doi == "10.1234/doaj.2023.01"
    assert candidate.open_download_urls[0] == "https://journal.example.org/article/1.pdf"
    assert candidate.license_label == "CC BY 4.0"
    assert candidate.language == "pt"
    assert candidate.language_from_record is True
    assert "retrieval%20augmented%20generation" in http.calls[0].url
