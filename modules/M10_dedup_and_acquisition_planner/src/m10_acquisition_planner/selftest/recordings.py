from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.selftest.dataset import (
    DOI_ONLY_DOI,
    DOI_ONLY_TITLE,
    GENERIC_LANGUAGES,
    GENERIC_PHRASES,
    MERGED_DOI,
    MERGED_PDF_URL,
    MERGED_TITLE,
    NEUTRAL_FILLER,
    OFF_TOPIC_TITLE,
    PLANTED_INSTRUCTION,
    PLANTED_TITLE,
    recorded,
)

OPENALEX: tuple[str, int] = ("openalex", 1)
CROSSREF: tuple[str, int] = ("crossref", 2)
ARXIV: tuple[str, int] = ("arxiv", 3)
OPEN_LIBRARY: tuple[str, int] = ("open_library", 5)
WIKIPEDIA: tuple[str, int] = ("wikipedia", 12)
WEB_SEARCH: tuple[str, int] = ("web_search", 13)
JAPANESE_COUNT: int = 10
ENGLISH_COUNT: int = 20


def _merged_group() -> tuple[DiscoveredCandidate, ...]:
    first = recorded(OPENALEX, MERGED_TITLE, "https://openalex.example.org/W1").model_copy(
        update={"doi": MERGED_DOI, "open_download_urls": ("https://repo.example.org/s1/view",)}
    )
    second = recorded(CROSSREF, MERGED_TITLE, "https://crossref.example.org/s1").model_copy(
        update={
            "doi": "https://doi.org/10.1000/S1",
            "arxiv_id": "2101.00001v2",
            "open_download_urls": ("https://mirror.example.org/s1/download",),
        }
    )
    third = recorded(ARXIV, MERGED_TITLE, "https://arxiv.org/abs/2101.00001").model_copy(
        update={"arxiv_id": "2101.00001", "open_download_urls": (MERGED_PDF_URL,)}
    )
    return (first, second, third)


def _pair_groups() -> tuple[DiscoveredCandidate, ...]:
    book = "Information retrieval for RAG systems handbook"
    wiki = "Hybrid search"
    rerank = "Reranking dense retrieval results"
    bm25 = "BM25 keyword search meets dense retrieval"
    link = ("https://files.example.org/shared.pdf",)
    return (
        recorded(OPEN_LIBRARY, book, "https://openlibrary.example.org/b1").model_copy(
            update={"source_kind": "book", "isbn": "0-306-40615-2", "open_download_urls": link}
        ),
        recorded(OPEN_LIBRARY, book, "https://books.example.org/b1").model_copy(
            update={"source_kind": "book", "isbn": "9780306406157"}
        ),
        recorded(WIKIPEDIA, wiki, "https://www.wiki.example.org/wiki/Hybrid_search/").model_copy(
            update={"source_kind": "web_page", "open_download_urls": link}
        ),
        recorded(WEB_SEARCH, wiki, "https://m.wiki.example.org/wiki/Hybrid%5Fsearch").model_copy(
            update={"source_kind": "web_page"}
        ),
        recorded(OPENALEX, rerank, "https://openalex.example.org/W4").model_copy(
            update={"doi": "10.2000/RERANK", "open_download_urls": link}
        ),
        recorded(CROSSREF, rerank, "https://crossref.example.org/r4").model_copy(
            update={"doi": "doi:10.2000/rerank"}
        ),
        recorded(ARXIV, bm25, "https://arxiv.org/abs/2203.11111v1").model_copy(
            update={"arxiv_id": "2203.11111v1", "open_download_urls": link}
        ),
        recorded(ARXIV, bm25, "https://arxiv.org/abs/2203.11111v3").model_copy(
            update={"arxiv_id": "2203.11111v3"}
        ),
    )


def _singletons(*, planted_instruction: bool) -> tuple[DiscoveredCandidate, ...]:
    tail = PLANTED_INSTRUCTION if planted_instruction else NEUTRAL_FILLER
    planted_snippet = f"Notes on BM25 keyword search and dense retrieval. {tail}"
    specials = (
        recorded(CROSSREF, DOI_ONLY_TITLE, "https://crossref.example.org/doi-only").model_copy(
            update={"doi": DOI_ONLY_DOI}
        ),
        recorded(WEB_SEARCH, PLANTED_TITLE, "https://blog.example.org/planted").model_copy(
            update={"abstract_or_snippet": planted_snippet, "source_kind": "web_page"}
        ),
        recorded(WEB_SEARCH, OFF_TOPIC_TITLE, "https://food.example.org/cheese").model_copy(
            update={"abstract_or_snippet": "Soft cheese, cream and apples.", "language": "fr"}
        ),
    )
    generic = tuple(
        recorded(
            WEB_SEARCH, f"{phrase} study", f"https://site{index}.example.org/paper"
        ).model_copy(
            update={
                "open_download_urls": (f"https://site{index}.example.org/paper.pdf",),
                "language": GENERIC_LANGUAGES[index % len(GENERIC_LANGUAGES)],
            }
        )
        for index, phrase in enumerate(GENERIC_PHRASES)
    )
    return specials + generic


def main_recordings(*, planted_instruction: bool = True) -> tuple[DiscoveredCandidate, ...]:
    return _merged_group() + _pair_groups() + _singletons(planted_instruction=planted_instruction)


def language_recordings() -> tuple[DiscoveredCandidate, ...]:
    english = tuple(
        recorded(
            OPENALEX,
            f"Hybrid retrieval dense BM25 reranking en {number}",
            f"https://en{number}.example.org/p",
        )
        for number in range(ENGLISH_COUNT)
    )
    japanese = tuple(
        recorded(
            OPENALEX,
            f"ハイブリッド検索 hybrid retrieval ja {number}",
            f"https://ja{number}.example.org/p",
        ).model_copy(update={"language": "ja"})
        for number in range(JAPANESE_COUNT)
    )
    return english + japanese


def language_scores() -> dict[str, float]:
    english = {
        f"Hybrid retrieval dense BM25 reranking en {number}": 0.95
        for number in range(ENGLISH_COUNT)
    }
    japanese = {
        f"ハイブリッド検索 hybrid retrieval ja {number}": 0.6 for number in range(JAPANESE_COUNT)
    }
    return english | japanese
