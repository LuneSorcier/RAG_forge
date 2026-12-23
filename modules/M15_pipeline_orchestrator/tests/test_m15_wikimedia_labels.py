import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, JsonValue, LanguageCode, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m06_harvest_core.contracts import (
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m15_pipeline.demo.adapters import DemoHttpClient
from m15_pipeline.services import WikimediaLabelResolver, production_planning

LANGUAGES: tuple[LanguageCode, ...] = ("en", "pt", "de", "zh")


class CannedWikipedia(DemoHttpClient):
    def __init__(self, answers: Mapping[str, JsonValue | Exception]) -> None:
        self._answers = answers
        self.calls: list[tuple[str, dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (headers, secret_params)
        self.calls.append((url, dict(params)))
        answer = self._answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _url(language: str) -> str:
    return f"https://{language}.wikipedia.org/w/api.php"


def _page(**fields: JsonValue) -> JsonValue:
    return {"query": {"pages": [dict(fields)]}}


def test_wikimedia_resolver_reads_interlanguage_titles(context: RuntimeContext) -> None:
    http = CannedWikipedia(
        {
            _url("en"): _page(
                title="Sociocracy",
                langlinks=[
                    {"lang": "de", "title": "Soziokratie"},
                    {"lang": "pt", "title": "Sociocracia (governança)"},
                    {"lang": "simple", "title": "Sociocracy"},
                    "damaged",
                ],
            )
        }
    )
    labels = WikimediaLabelResolver(context, http).resolve_labels("Sociocracy", LANGUAGES)
    assert labels == {"en": "Sociocracy", "de": "Soziokratie", "pt": "Sociocracia"}
    assert len(http.calls) == 1
    assert http.calls[0][1]["titles"] == "Sociocracy"


def test_wikimedia_resolver_tries_the_prompt_language_when_english_has_no_page(
    context: RuntimeContext,
) -> None:
    http = CannedWikipedia(
        {
            _url("en"): _page(title="Sociocracia", missing=True),
            _url("pt"): _page(
                title="Sociocracia", langlinks=[{"lang": "en", "title": "Sociocracy"}]
            ),
        }
    )
    labels = WikimediaLabelResolver(context, http).resolve_labels("Sociocracia", LANGUAGES)
    assert labels == {"pt": "Sociocracia", "en": "Sociocracy"}
    assert [url for url, _ in http.calls] == [_url("en"), _url("pt")]


def test_wikimedia_resolver_ignores_disambiguation_pages(context: RuntimeContext) -> None:
    page = _page(
        title="Mercury",
        pageprops={"disambiguation": ""},
        langlinks=[{"lang": "de", "title": "Merkur"}],
    )
    http = CannedWikipedia({_url("en"): page, _url("pt"): page})
    assert WikimediaLabelResolver(context, http).resolve_labels("Mercury", LANGUAGES) == {}


@pytest.mark.parametrize(
    "answer",
    [
        ProviderHttpError(403, "https://en.wikipedia.org/w/api.php"),
        ProviderTimeout("slow"),
        ProviderRateLimited("busy"),
        ProviderResponseInvalid("damaged"),
    ],
)
def test_wikimedia_resolver_returns_nothing_on_network_errors(
    context: RuntimeContext, answer: Exception
) -> None:
    http = CannedWikipedia({_url("en"): answer})
    assert WikimediaLabelResolver(context, http).resolve_labels("Sociocracy", LANGUAGES) == {}
    records = [
        json.loads(line)
        for line in context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    failures = [item for item in records if item["event"] == "interlanguage_lookup_failed"]
    assert [item["payload"]["error"] for item in failures] == [type(answer).__name__]


@pytest.mark.parametrize("answer", [None, [], {"query": []}, {"query": {"pages": ["x"]}}])
def test_wikimedia_resolver_returns_nothing_on_unexpected_answers(
    context: RuntimeContext, answer: JsonValue
) -> None:
    http = CannedWikipedia({_url("en"): answer, _url("pt"): answer})
    assert WikimediaLabelResolver(context, http).resolve_labels("Sociocracy", LANGUAGES) == {}


def test_wikimedia_resolver_lets_cancellation_through(context: RuntimeContext) -> None:
    http = CannedWikipedia({_url("en"): Cancelled()})
    with pytest.raises(Cancelled):
        WikimediaLabelResolver(context, http).resolve_labels("Sociocracy", LANGUAGES)


def test_production_planning_uses_the_wikimedia_resolver(context: RuntimeContext) -> None:
    services = production_planning(context, FakeEmbeddingEngine())
    assert isinstance(services.interlanguage_resolver, WikimediaLabelResolver)
