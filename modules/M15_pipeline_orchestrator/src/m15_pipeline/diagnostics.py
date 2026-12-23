from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import DepthProfileName, LanguageCode
from m05_query_planner.contracts import BriefSettings, SemanticResearchBrief
from m06_harvest_core.contracts import HarvestBatch, ProviderStatus
from m10_acquisition_planner.contracts import AcquisitionPlan, RankingMode
from m15_pipeline.contracts import MODULE_ID, ProviderDiagnostic
from m15_pipeline.events import EventEmitter
from m15_pipeline.reading_list import CanonicalHints

DEGRADED_RANKING_MODES: frozenset[str] = frozenset({"embedding_only", "hybrid_partial"})
ALERT_PROVIDER_STATUSES: frozenset[str] = frozenset({"error", "timeout", "rate_limited"})
MAX_PROVIDER_DETAIL_CHARS: int = 160
FALLBACK_LANGUAGE_WARNING: str = (
    "LLM was unavailable during planning; non-prompt search languages were skipped "
    "and only the prompt language was searched."
)


@dataclass(frozen=True)
class BuildDiagnostics:
    ranking_mode: str | None = None
    provider_diagnostics: tuple[ProviderDiagnostic, ...] = ()


@dataclass(frozen=True)
class PlannedBuild:
    brief: SemanticResearchBrief
    plan: AcquisitionPlan
    diagnostics: BuildDiagnostics
    hints: CanonicalHints


def _to_diagnostic(context: RuntimeContext, status: ProviderStatus) -> ProviderDiagnostic:
    message = None if status.message is None else context.logger.redact_text(status.message)
    return ProviderDiagnostic(
        provider_name=status.provider_name,
        status=status.status,
        candidate_count=status.candidate_count,
        message=message,
    )


def provider_diagnostics_from_batch(
    context: RuntimeContext, batch: HarvestBatch
) -> tuple[ProviderDiagnostic, ...]:
    return tuple(_to_diagnostic(context, item) for item in batch.provider_statuses)


def _requested_language_count(
    context: RuntimeContext,
    depth_profile: DepthProfileName,
    search_languages: tuple[LanguageCode, ...] | None,
) -> int:
    if search_languages is not None:
        return len(dict.fromkeys(search_languages))
    brief_settings = context.section("brief", BriefSettings)
    limit = brief_settings.languages_per_profile[depth_profile]
    return min(limit, len(dict.fromkeys(brief_settings.search_languages)))


def warn_if_fallback_skipped_languages(
    context: RuntimeContext,
    depth_profile: DepthProfileName,
    search_languages: tuple[LanguageCode, ...] | None,
    brief: SemanticResearchBrief,
    emitter: EventEmitter,
) -> None:
    if (
        brief.planning_mode == "deterministic_fallback"
        and _requested_language_count(context, depth_profile, search_languages) > 1
    ):
        emitter.warning(FALLBACK_LANGUAGE_WARNING)


def _provider_warning_text(diag: ProviderDiagnostic) -> str:
    base = (
        f"Harvest provider '{diag.provider_name}' finished with status "
        f"'{diag.status}' ({diag.candidate_count} candidates)."
    )
    if not diag.message:
        return base
    detail = " ".join(diag.message.split())[:MAX_PROVIDER_DETAIL_CHARS]
    return f"{base} {detail}"


def _ranking_warning_text(mode: RankingMode) -> str:
    if mode == "hybrid_partial":
        return (
            "Ranking degraded to hybrid_partial because some LLM scoring batches failed; "
            "remaining sources fell back to embedding scores."
        )
    return (
        "Ranking degraded to embedding_only because LLM scoring was unavailable; "
        "results may be less accurate."
    )


def emit_provider_warnings(
    context: RuntimeContext,
    emitter: EventEmitter,
    diagnostics: tuple[ProviderDiagnostic, ...],
) -> None:
    for diag in diagnostics:
        if diag.status not in ALERT_PROVIDER_STATUSES:
            continue
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "provider_harvest_degraded",
            {
                "provider_name": diag.provider_name,
                "status": diag.status,
                "candidate_count": diag.candidate_count,
            },
        )
        emitter.warning(_provider_warning_text(diag))


def resolve_summary_ranking_mode(batch: HarvestBatch, plan: AcquisitionPlan) -> RankingMode | None:
    if not batch.candidates:
        return None
    return plan.ranking_mode


def emit_ranking_warning(
    context: RuntimeContext,
    emitter: EventEmitter,
    ranking_mode: RankingMode | None,
) -> None:
    if ranking_mode is None or ranking_mode not in DEGRADED_RANKING_MODES:
        return
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "ranking_mode_degraded",
        {"ranking_mode": ranking_mode},
    )
    emitter.warning(_ranking_warning_text(ranking_mode))
