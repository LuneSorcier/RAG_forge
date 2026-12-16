import json

import pytest
import trafilatura

from m13_content_extractor.html_extract import (
    collect_linked_documents,
    extract_web_html,
    is_academic_paywall_stub,
)


def test_collect_linked_documents_orders_academic_pdf_sources_and_blocks_unsafe_schemes() -> None:
    html = (
        "<html><head>"
        '<meta name="CITATION_PDF_URL" content="/article/download/42/99">'
        '<meta name="citation_pdf_url" content="javascript:alert(1)">'
        '<meta name="citation_pdf_url" content="file:///etc/passwd">'
        '<link rel="alternate" type="application/pdf; charset=utf-8" href="/alt-pdf">'
        '<link rel="alternate" type="application/pdf" href="data:application/pdf,abc">'
        '<link rel="stylesheet" type="application/pdf" href="/ignored.pdf">'
        "</head><body>"
        '<a href="/article/download/42/99">Dup Meta</a>'
        '<a href="/typed-stream" type="application/pdf">Stream</a>'
        '<a href="/content/pdf/10.1007/ch1">View</a>'
        '<a href="/article/download/123" title="Download PDF">Get</a>'
        '<a href="/article/download/456">Download PDF</a>'
        '<a href="/article/download/789">Dataset ZIP</a>'
        '<a href="/pdf/help.html">PDF Help</a>'
        '<a href="https://files.example/paper.pdf">Direct PDF</a>'
        '<a href="http://[bad/paper.pdf">Malformed</a>'
        '<a href="https://files.example/a\nb.pdf">Control</a>'
        '<a href="javascript:void(0)" type="application/pdf">Bad Anchor</a>'
        "</body></html>"
    )
    links = collect_linked_documents(html, "https://journal.example/articles/42", 20)
    assert links == (
        "https://journal.example/article/download/42/99",
        "https://journal.example/alt-pdf",
        "https://journal.example/typed-stream",
        "https://journal.example/content/pdf/10.1007/ch1",
        "https://journal.example/article/download/123",
        "https://journal.example/article/download/456",
        "https://files.example/paper.pdf",
    )


def test_extract_web_html_stops_after_stage_one_when_rich(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []
    long_md = " ".join(f"token{i}" for i in range(95))

    def _fake_extract(html_text: str, **kwargs: object) -> str | None:
        _ = html_text
        calls.append(dict(kwargs))
        return long_md

    monkeypatch.setattr(trafilatura, "extract", _fake_extract)
    md, _ = extract_web_html("<html><body><p>text</p></body></html>", "https://ex.org/1", 5)
    assert md == long_md
    assert len(calls) == 1
    assert "favor_recall" not in calls[0]


def test_extract_web_html_retries_with_favor_recall_then_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recall_calls: list[bool] = []
    recalled_md = " ".join(f"recalled{i}" for i in range(60))

    def _short_then_rich(html_text: str, **kwargs: object) -> str | None:
        _ = html_text
        favor = bool(kwargs.get("favor_recall", False))
        recall_calls.append(favor)
        return recalled_md if favor else "Short stub"

    monkeypatch.setattr(trafilatura, "extract", _short_then_rich)
    md, _ = extract_web_html("<html><body><main><p>Body</p></main></body></html>", None, 5)
    assert md == recalled_md
    assert recall_calls == [False, True]

    empty_calls: list[bool] = []

    def _always_none(html_text: str, **kwargs: object) -> str | None:
        _ = html_text
        empty_calls.append(bool(kwargs.get("favor_recall", False)))
        return None

    monkeypatch.setattr(trafilatura, "extract", _always_none)
    fallback_md, _ = extract_web_html(
        "<html><body><main><h2>Heading</h2><p>Fallback body.</p></main></body></html>",
        None,
        5,
    )
    assert empty_calls == [False, True]
    assert "## Heading" in fallback_md
    assert "Fallback body." in fallback_md


@pytest.mark.parametrize(
    "json_ld_obj",
    [
        {
            "@context": "https://schema.org",
            "@type": "ScholarlyArticle",
            "isAccessibleForFree": False,
        },
        {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "WebPage"},
                {"@type": "ScholarlyArticle", "isAccessibleForFree": False},
            ],
        },
        {
            "@context": "https://schema.org",
            "@type": "ScholarlyArticle",
            "hasPart": {"@type": "WebPageElement", "isAccessibleForFree": "false"},
        },
    ],
)
def test_paywall_detects_schema_org_json_ld(json_ld_obj: dict[str, object]) -> None:
    encoded = json.dumps(json_ld_obj)
    html = (
        "<html><head>"
        f'<script type="application/ld+json">{encoded}</script>'
        "</head><body><main><p>Abstract only.</p></main></body></html>"
    )
    assert is_academic_paywall_stub(html, "Abstract only.") is True
    long_article = " ".join(f"word{i}" for i in range(1550))
    assert is_academic_paywall_stub(html, long_article) is False


def test_paywall_ignores_free_json_ld_and_survives_malformed_or_deep_json_ld() -> None:
    free_html = (
        '<html><head><script type="application/ld+json">'
        '{"@type": "ScholarlyArticle", "isAccessibleForFree": true}'
        "</script></head><body><p>Open access abstract.</p></body></html>"
    )
    assert is_academic_paywall_stub(free_html, "Open access abstract.") is False

    deep_json = '{"a":' * 600 + "1" + "}" * 600
    adversarial_html = (
        "<html><head>"
        '<script type="application/ld+json">{not valid json</script>'
        '<script type="application/ld+json">null</script>'
        '<script type="application/ld+json">12345</script>'
        '<script type="application/ld+json">"plain string"</script>'
        f'<script type="application/ld+json">{deep_json}</script>'
        "</head><body><p>Clean open text.</p></body></html>"
    )
    assert is_academic_paywall_stub(adversarial_html, "Clean open text.") is False

    recovered_html = (
        "<html><head>"
        '<script type="application/ld+json">{broken</script>'
        '<script type="application/ld+json">{"isAccessibleForFree": false}</script>'
        "</head><body><p>Locked stub.</p></body></html>"
    )
    assert is_academic_paywall_stub(recovered_html, "Locked stub.") is True


@pytest.mark.parametrize(
    "phrase",
    [
        "この記事を購入",
        "論文を購入",
        "機関認証",
        "논문 구매",
        "기관 로그인",
        "购买本文",
        "机构登录",
        "Comprar este artigo",
        "Acesso institucional",
        "Comprar este artículo",
        "Acceso institucional",
        "Acheter cet article",
        "Accès institutionnel",
        "Diesen Artikel kaufen",
        "Institutioneller Zugang",
    ],
)
def test_paywall_detects_multilingual_phrases_with_word_limit_guard(phrase: str) -> None:
    html = f"<html><body><main><p>Short abstract.</p><p>{phrase}</p></main></body></html>"
    assert is_academic_paywall_stub(html, "Short abstract.") is True
    long_text = " ".join(f"content{i}" for i in range(1550))
    assert is_academic_paywall_stub(html, long_text) is False
