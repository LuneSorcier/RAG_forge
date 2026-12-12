from pathlib import Path

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, LanguageCode
from m04_embeddings.api import build_engine
from m04_embeddings.contracts import EmbeddingEngine
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionRequest
from m15_pipeline.contracts import MODULE_ID, BuildSettings
from m15_pipeline.selftest.lab import SelfTestCheck, verdict
from m15_pipeline.topic_check import TopicVerdict, check_topic, topic_query_text

COOKING_SENTENCE: str = (
    "With the real embedding model, a cooking text is rejected as off-topic and a RAG paper "
    "is accepted"
)
JAPANESE_SENTENCE: str = (
    "With the real embedding model, a Japanese paper about retrieval-augmented generation is "
    "accepted for an English brief"
)
BRIEF_TITLE: str = "Retrieval-Augmented Generation"
BRIEF_THEMES: tuple[str, ...] = (
    "retrieval-augmented generation",
    "hybrid search",
    "dense passage retrieval",
    "large language models",
    "question answering",
)
COOKING_FILE: str = "topic_cooking.txt"
RAG_EN_FILE: str = "topic_rag_paper_en.txt"
RAG_JA_FILE: str = "topic_rag_paper_ja.txt"


def fixtures_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "tests" / "fixtures"


def _fixture_verdict(
    context: RuntimeContext, engine: EmbeddingEngine, file_name: str, language: LanguageCode
) -> TopicVerdict:
    request = ExtractionRequest(
        canonical_id=CanonicalSourceId(f"fixture:{file_name}"),
        file_path=fixtures_dir() / file_name,
        source_title=file_name,
        source_kind="academic_paper",
        language_hint=language,
        hint_from_record=True,
    )
    outcome = extract(context, request, engine.count_tokens)
    texts = tuple(chunk.markdown_text for chunk in outcome.chunks)
    minimum = context.section("build", BuildSettings).min_topic_similarity
    found = check_topic(engine, topic_query_text(BRIEF_TITLE, BRIEF_THEMES), texts, minimum)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "topic_fixture_measured",
        {"file": file_name, "relevance": round(found.relevance, 4), "passed": found.passed},
    )
    return found


def _accepted(found: TopicVerdict) -> str:
    return f"{'accepted' if found.passed else 'rejected'}({found.relevance:.3f})"


def check_cooking_and_rag(context: RuntimeContext) -> SelfTestCheck:
    engine = build_engine(context)
    cooking = _fixture_verdict(context, engine, COOKING_FILE, "en")
    paper = _fixture_verdict(context, engine, RAG_EN_FILE, "en")
    actual = f"cooking={not cooking.passed} rag_paper={paper.passed}"
    detail = f" ({_accepted(cooking)}, {_accepted(paper)})"
    check = verdict(COOKING_SENTENCE, "cooking=True rag_paper=True", actual)
    return check.model_copy(update={"actual": actual + detail})


def check_japanese_paper(context: RuntimeContext) -> SelfTestCheck:
    engine = build_engine(context)
    paper = _fixture_verdict(context, engine, RAG_JA_FILE, "ja")
    check = verdict(JAPANESE_SENTENCE, "japanese_paper=True", f"japanese_paper={paper.passed}")
    return check.model_copy(update={"actual": f"{check.actual} ({_accepted(paper)})"})
