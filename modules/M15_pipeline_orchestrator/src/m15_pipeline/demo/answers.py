from m05_query_planner.contracts import BriefDraft, QuerySetDraft
from m10_acquisition_planner.contracts import CandidateScore, ScoreBatch
from m15_pipeline.demo.content import DEMO_THEMES, DEMO_TITLE

TOP_SCORE: float = 0.95
SCORE_STEP: float = 0.05


def brief_draft_answer() -> str:
    draft = BriefDraft(
        prompt_language="en",
        canonical_title=DEMO_TITLE,
        subject_domain="information retrieval",
        core_themes=DEMO_THEMES,
        sub_questions=("How does hybrid search help offline RAG?",),
        inclusion_criteria=("Sources about hybrid search or retrieval augmented generation",),
        exclusion_criteria=("Sources unrelated to retrieval",),
        language_order=("en",),
        query_sets=(
            QuerySetDraft(
                language="en",
                academic_queries=("offline hybrid rag", "hybrid search", "rag survey"),
                book_queries=("hybrid search handbook", "rag book", "retrieval introduction"),
                web_queries=("hybrid search tutorial", "offline rag guide", "rag discussion"),
            ),
        ),
    )
    return draft.model_dump_json()


def score_batch_answers(candidate_count: int, batch_size: int) -> tuple[str, ...]:
    answers: list[str] = []
    for start in range(0, candidate_count, batch_size):
        size = min(batch_size, candidate_count - start)
        scores = tuple(
            CandidateScore(
                number=offset,
                score=round(TOP_SCORE - SCORE_STEP * (start + offset - 1), 2),
                rationale="Demo ranking fixed by the demo kit",
            )
            for offset in range(1, size + 1)
        )
        answers.append(ScoreBatch(scores=scores).model_dump_json())
    return tuple(answers)
