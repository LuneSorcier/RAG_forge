from dataclasses import dataclass

from m15_pipeline.demo.pdf import build_text_pdf

DEMO_TITLE: str = "Offline Hybrid RAG"
DEMO_THEMES: tuple[str, ...] = (
    "hybrid search",
    "retrieval augmented generation",
    "local knowledge packs",
)
DOI_PREFIX: str = "10.5555/rag-forge-demo"
PDF_TYPE: str = "application/pdf"
HTML_TYPE: str = "text/html; charset=utf-8"
LOGIN_PAGE_HTML: str = (
    "<!DOCTYPE html><html><head><title>Sign in</title></head><body>"
    "<h1>Library portal</h1><p>Please sign in to continue.</p>"
    '<form method="post"><input name="user"><input name="password" type="password">'
    "<button>Sign in</button></form></body></html>"
)
SIGN_IN_PAGE_HTML: str = (
    "<!DOCTYPE html><html><head><title>Demo sign-in</title></head><body>"
    "<h1>Demo sign-in page</h1><p>This page stands in for a portal that needs the operator."
    "</p></body></html>"
)


@dataclass(frozen=True)
class DemoSource:
    number: int
    title: str
    snippet: str
    pages: tuple[str, ...]
    open_link: bool = True
    login_page: bool = False

    @property
    def doi(self) -> str:
        return f"{DOI_PREFIX}.{self.number}"

    @property
    def file_name(self) -> str:
        return f"source-{self.number}.pdf"

    def file_bytes(self) -> bytes:
        if self.login_page:
            return LOGIN_PAGE_HTML.encode("utf-8")
        return build_text_pdf(self.pages)


HYBRID_PAGE: str = (
    "Offline hybrid RAG combines hybrid search with retrieval augmented generation. "
    "Hybrid search merges keyword search and vector search, so offline hybrid RAG finds "
    "the passages a local model needs. Retrieval augmented generation grounds every answer "
    "in retrieved passages from local knowledge packs, and hybrid search keeps that "
    "retrieval precise for names, codes and paraphrases alike."
)
PACKS_PAGE: str = (
    "Local knowledge packs store the text, the keyword index and the vector index of "
    "every source, so offline hybrid RAG can run hybrid search without a network. "
    "Retrieval augmented generation over local knowledge packs keeps answers grounded, "
    "and hybrid search ranks the best passages first for the generation step."
)
FUSION_PAGE: str = (
    "Reciprocal rank fusion merges the keyword search list and the vector search list. "
    "Hybrid search with rank fusion gives offline hybrid RAG stable retrieval, and "
    "retrieval augmented generation then cites the fused passages from local knowledge "
    "packs. Hybrid search is the retrieval core of offline RAG."
)


def _lead_source(number: int, pages: tuple[str, ...]) -> DemoSource:
    return DemoSource(
        number=number,
        title="Offline Hybrid RAG with Hybrid Search",
        snippet="Offline hybrid RAG uses hybrid search for retrieval augmented generation "
        "over local knowledge packs.",
        pages=pages,
    )


def standard_sources() -> tuple[DemoSource, ...]:
    return (
        _lead_source(1, (HYBRID_PAGE, PACKS_PAGE)),
        DemoSource(
            number=2,
            title="Hybrid Search for Retrieval Augmented Generation",
            snippet="Hybrid search improves retrieval augmented generation in offline RAG.",
            pages=(HYBRID_PAGE, FUSION_PAGE),
        ),
        DemoSource(
            number=3,
            title="Local Knowledge Packs for Offline RAG",
            snippet="Local knowledge packs keep hybrid search running offline.",
            pages=(PACKS_PAGE,),
        ),
        DemoSource(
            number=4,
            title="Hybrid Retrieval Portal Collection",
            snippet="Portal copy of a hybrid retrieval study.",
            pages=(),
            login_page=True,
        ),
        DemoSource(
            number=5,
            title="Reciprocal Rank Fusion in Retrieval",
            snippet="Rank fusion for keyword and vector lists.",
            pages=(FUSION_PAGE,),
        ),
        DemoSource(
            number=6,
            title="Evaluating Generation Pipelines",
            snippet="An evaluation study.",
            pages=(FUSION_PAGE, HYBRID_PAGE),
        ),
    )


def handoff_sources() -> tuple[DemoSource, ...]:
    return (
        _lead_source(11, (HYBRID_PAGE,)),
        DemoSource(
            number=12,
            title="Hybrid Search Behind a Sign-in Portal",
            snippet="Hybrid search study served by a portal that needs the operator.",
            pages=(PACKS_PAGE,),
            open_link=False,
        ),
    )


def all_sources() -> tuple[DemoSource, ...]:
    return standard_sources() + handoff_sources()
