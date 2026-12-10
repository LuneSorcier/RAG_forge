import json
from collections.abc import Sequence
from types import MappingProxyType

from m02_runtime.contracts import LanguageCode
from m05_query_planner.contracts import BriefDraft, QueryRepair, QuerySetDraft

NATIVE_TERMS: MappingProxyType[LanguageCode, str] = MappingProxyType(
    {
        "en": "hybrid retrieval",
        "zh": "混合检索",
        "ru": "гибридный поиск",
        "de": "Hybride Suche",
        "fr": "recherche hybride",
        "es": "búsqueda híbrida",
        "pt": "busca híbrida",
        "hi": "हाइब्रिड खोज",
        "bn": "হাইব্রিড অনুসন্ধান",
        "ar": "البحث الهجين",
        "ja": "ハイブリッド検索",
        "ko": "하이브리드 검색",
        "pl": "wyszukiwanie hybrydowe",
        "tr": "hibrit arama",
        "el": "υβριδική αναζήτηση",
        "it": "ricerca ibrida",
        "nl": "hybride zoeken",
        "la": "quaesitio hybrida",
        "ur": "ہائبرڈ تلاش",
        "ta": "கலப்பின தேடல்",
        "mr": "संकरित शोध",
        "id": "pencarian hibrida",
        "vi": "tìm kiếm kết hợp",
        "th": "การค้นหาแบบไฮบริด",
        "tl": "pinagsamang paghahanap",
        "sw": "utafutaji mseto",
        "yo": "àwárí àpapọ̀",
        "am": "ድብልቅ ፍለጋ",
        "ha": "binciken haɗaka",
        "uk": "гібридний пошук",
        "ro": "căutare hibridă",
        "hu": "hibrid keresés",
        "uz": "gibrid qidiruv",
    }
)


def make_valid_query_set_draft(language: LanguageCode) -> QuerySetDraft:
    term = NATIVE_TERMS[language]
    return QuerySetDraft(
        language=language,
        academic_queries=(f"{term} survey", f"{term} benchmark", f"{term} architecture"),
        book_queries=(f"{term} handbook", f"{term} textbook", f"{term} fundamentals"),
        web_queries=(f"{term} guide", f"{term} tutorial", f"{term} examples"),
    )


def make_invalid_latin_japanese_draft() -> QuerySetDraft:
    return QuerySetDraft(
        language="ja",
        academic_queries=("hybrid retrieval survey", "hybrid retrieval paper", "dense sparse"),
        book_queries=("hybrid retrieval book", "vector search guide", "bm25 handbook"),
        web_queries=("hybrid retrieval blog", "rag tutorial", "search overview"),
    )


def make_brief_draft_json(
    *,
    prompt_language: str,
    language_order: Sequence[str],
    query_sets: Sequence[QuerySetDraft],
    canonical_title: str = "Hybrid Retrieval for Offline Knowledge Packs",
) -> str:
    draft = BriefDraft(
        prompt_language=prompt_language,
        canonical_title=canonical_title,
        subject_domain="information retrieval",
        core_themes=("hybrid retrieval", "bm25", "vector similarity"),
        sub_questions=("How does reciprocal rank fusion combine sparse and dense scores?",),
        inclusion_criteria=("Peer-reviewed or technical documentation on hybrid search",),
        exclusion_criteria=("Unrelated marketing material",),
        language_order=tuple(language_order),
        query_sets=tuple(query_sets),
    )
    return json.dumps(draft.model_dump(mode="json"), ensure_ascii=False)


def make_repair_json(query_sets: Sequence[QuerySetDraft]) -> str:
    repair = QueryRepair(query_sets=tuple(query_sets))
    return json.dumps(repair.model_dump(mode="json"), ensure_ascii=False)
