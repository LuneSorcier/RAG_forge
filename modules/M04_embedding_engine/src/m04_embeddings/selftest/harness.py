import functools
import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingEngine
from m04_embeddings.factory import build_engine
from m04_embeddings.fastembed_engine import MODULE_ID
from m04_embeddings.selftest.checks import (
    CAT_SENTENCE,
    DIMENSIONS_SENTENCE,
    OFFLINE_SENTENCE,
    SCRIPTS_SENTENCE,
    SPANISH_SENTENCE,
    STORAGE_SENTENCE,
    UNKNOWN_MODEL_SENTENCE,
    SelfTestCheck,
    check_closer,
    check_dimensions,
    check_model_storage,
    check_unknown_model,
    guarded_check,
)
from m04_embeddings.selftest.offline_check import check_offline

HYBRID_PAIR: tuple[str, str] = ("hybrid search", "chocolate cake")
CAT_PAIR: tuple[str, str] = ("The cat sleeps on the couch", "Quarterly tax invoice")
SCRIPT_PROBES: tuple[str, ...] = ("ハイブリッド検索", "гибридный поиск", "हाइब्रिड खोज")


def _planned_checks(
    context: RuntimeContext,
    engine: Callable[[], EmbeddingEngine],
) -> list[tuple[str, Callable[[], SelfTestCheck]]]:
    return [
        (STORAGE_SENTENCE, lambda: check_model_storage(context, engine())),
        (DIMENSIONS_SENTENCE, lambda: check_dimensions(engine())),
        (
            CAT_SENTENCE,
            lambda: check_closer(engine(), CAT_SENTENCE, ("O gato dorme no sofá",), CAT_PAIR),
        ),
        (
            SPANISH_SENTENCE,
            lambda: check_closer(engine(), SPANISH_SENTENCE, ("búsqueda híbrida",), HYBRID_PAIR),
        ),
        (
            SCRIPTS_SENTENCE,
            lambda: check_closer(engine(), SCRIPTS_SENTENCE, SCRIPT_PROBES, HYBRID_PAIR),
        ),
        (OFFLINE_SENTENCE, lambda: check_offline(context)),
        (UNKNOWN_MODEL_SENTENCE, lambda: check_unknown_model(context)),
    ]


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    engine = functools.cache(lambda: build_engine(context))
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(context, engine):
        check = guarded_check(sentence, probe)
        context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def run_m04_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_checks(context)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID,
            "INFO",
            "selftest_finished",
            {"passed": passed_count, "total": len(checks)},
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
