import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import (
    BriefDraft,
    CanonicalWorkHint,
    ResearchPromptInput,
    SemanticResearchBrief,
)
from m05_query_planner.prompts import build_brief_request
from m05_query_planner.selftest.fixtures import make_brief_draft_json, make_valid_query_set_draft

ANCHOR_FIELDS = (
    "mandatory_anchors",
    "canonical_works",
    "key_entities_and_hubs",
    "disambiguation_exclusions",
    "domain_profile",
)


def _draft_payload(**extra: object) -> dict[str, object]:
    payload: dict[str, object] = json.loads(
        make_brief_draft_json(
            prompt_language="en",
            language_order=("en",),
            query_sets=(make_valid_query_set_draft("en"),),
        )
    )
    for name in ANCHOR_FIELDS:
        payload.pop(name, None)
    return payload | extra


def _plan(tmp_path: Path, answers: tuple[str, ...]) -> SemanticResearchBrief:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        return plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Sociocracy", depth_profile="quick", search_languages=("en",)
            ),
            FakeLlmGateway(answers=answers, reachable=bool(answers)),
        )


def test_brief_carries_cleaned_research_anchors(tmp_path: Path) -> None:
    payload = _draft_payload(
        mandatory_anchors=[" Sociocracy ", "sociocracy", "", "Dynamic governance"],
        canonical_works=[
            {
                "title": " Many Voices One Song ",
                "authors": ["Ted J. Rau", " ", "Jerry Koch-Gonzalez"],
                "work_kind": "book",
                "rationale": "Core manual",
            },
            {"title": "many voices one song"},
            {"title": "  "},
        ],
        key_entities_and_hubs=["Gerard Endenburg", "Sociocracy For All", "gerard endenburg"],
        disambiguation_exclusions=["Biological tissue", " "],
        domain_profile="social_governance_business",
    )
    brief = _plan(tmp_path, (json.dumps(payload),))
    assert brief.mandatory_anchors == ("Sociocracy", "Dynamic governance")
    assert brief.canonical_works == (
        CanonicalWorkHint(
            title="Many Voices One Song",
            authors=("Ted J. Rau", "Jerry Koch-Gonzalez"),
            work_kind="book",
            rationale="Core manual",
        ),
    )
    assert brief.key_entities_and_hubs == ("Gerard Endenburg", "Sociocracy For All")
    assert brief.disambiguation_exclusions == ("Biological tissue",)
    assert brief.domain_profile == "social_governance_business"


def test_draft_and_brief_without_new_fields_use_neutral_defaults(tmp_path: Path) -> None:
    brief = _plan(tmp_path, (json.dumps(_draft_payload()),))
    assert brief.planning_mode == "llm"
    stored = brief.model_dump(mode="json")
    for name in ANCHOR_FIELDS:
        stored.pop(name)
    reloaded = SemanticResearchBrief.model_validate(stored)
    assert reloaded.mandatory_anchors == ()
    assert reloaded.canonical_works == ()
    assert reloaded.key_entities_and_hubs == ()
    assert reloaded.disambiguation_exclusions == ()
    assert reloaded.domain_profile == "general"


def test_deterministic_fallback_stays_general_without_anchors(tmp_path: Path) -> None:
    brief = _plan(tmp_path, ())
    assert brief.planning_mode == "deterministic_fallback"
    assert brief.mandatory_anchors == ()
    assert brief.canonical_works == ()
    assert brief.domain_profile == "general"


def test_mixed_script_anchors_are_removed(tmp_path: Path) -> None:
    payload = _draft_payload(mandatory_anchors=["Sociocracy", "社会okratia", "RAG技术"])
    brief = _plan(tmp_path, (json.dumps(payload),))
    assert brief.mandatory_anchors == ("Sociocracy", "RAG技术")


def test_brief_hash_depends_on_research_anchors(tmp_path: Path) -> None:
    plain = _plan(tmp_path, (json.dumps(_draft_payload()),))
    routed = _plan(tmp_path, (json.dumps(_draft_payload(domain_profile="humanities")),))
    anchored = _plan(tmp_path, (json.dumps(_draft_payload(mandatory_anchors=["Sociocracy"])),))
    assert len({plain.brief_hash, routed.brief_hash, anchored.brief_hash}) == 3


def test_unknown_domain_profile_and_work_kind_are_rejected() -> None:
    with pytest.raises(ValidationError):
        BriefDraft.model_validate(_draft_payload(domain_profile="astrology"))
    with pytest.raises(ValidationError):
        CanonicalWorkHint.model_validate({"title": "Any", "work_kind": "podcast"})


def test_system_prompt_requests_entities_and_three_query_tiers() -> None:
    prompt = build_brief_request("Sociocracy", ("en", "pt"), 2, ("en",)).system_prompt
    for name in ANCHOR_FIELDS:
        assert name in prompt
    for profile in (
        "stem_biomed",
        "stem_cs_physics",
        "social_governance_business",
        "humanities",
        "general",
    ):
        assert profile in prompt
    lowered = prompt.casefold()
    assert "short core anchor" in lowered
    assert "facet" in lowered
    assert "canonical work" in lowered
    assert "author" in lowered
