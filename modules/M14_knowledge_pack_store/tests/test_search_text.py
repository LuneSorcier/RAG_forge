from m14_knowledge_store.contracts import RetrievalSettings
from m14_knowledge_store.retrieval import effective_top_k, fuse_rankings, make_snippet
from m14_knowledge_store.search_text import keyword_match_expression, search_form


def test_search_form_spaces_unspaced_scripts() -> None:
    assert search_form("混合检索").split() == ["混", "合", "检", "索"]
    assert search_form("ハイブリッド").split() == ["ハ", "イ", "ブ", "リ", "ッ", "ド"]
    assert search_form("hybrid search") == "hybrid search"


def test_search_form_removes_arabic_marks_and_tatweel() -> None:
    assert search_form("بَحْث") == "بحث"
    assert search_form("بـحث") == "بحث"


def test_search_form_applies_nfkc() -> None:
    assert search_form("\uff48\uff59\uff42\uff52\uff49\uff44") == "hybrid"


def test_keyword_expression_quotes_and_drops_punctuation() -> None:
    assert keyword_match_expression('say "hi" - :') == '"say" OR """hi"""'
    assert keyword_match_expression("- : --") is None
    assert keyword_match_expression("混合") == '"混 合"'


def test_keyword_expression_keeps_devanagari_word() -> None:
    assert keyword_match_expression("खोज") == '"खोज"'


def test_fuse_rankings_uses_reciprocal_rank() -> None:
    fused = fuse_rankings([1, 2], [2, 3], 60)
    assert [item.rowid for item in fused] == [2, 1, 3]
    assert fused[0].score == 1 / 62 + 1 / 61
    assert fused[0].keyword_rank == 2
    assert fused[0].semantic_rank == 1


def test_effective_top_k_defaults_and_caps() -> None:
    settings = RetrievalSettings()
    assert effective_top_k(None, settings) == 8
    assert effective_top_k(500, settings) == 50
    assert effective_top_k(3, settings) == 3


def test_snippet_is_cut_from_original_text() -> None:
    text = "x" * 300 + " A busca híbrida combina palavras."
    snippet = make_snippet(text, "busca")
    assert "busca híbrida" in snippet
    assert snippet.startswith("…")


def test_keyword_expression_drops_nul_bytes() -> None:
    assert keyword_match_expression("hybrid\x00search") == '"hybrid search"'
    assert keyword_match_expression("\x00") is None
    assert "\x00" not in search_form("a\x00b")
