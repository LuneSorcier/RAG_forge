# U06: Entity & Canonical-Work Research Brief, Script-Purity Validation & Domain Provider Routing

Mode: update
Modules: M05, M06, M10, M15
Blocked by: U02, U04
Allowed paths: uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Implement P1.1 ("Strings to Things") across `M05`, `M06`, `M10`, and `M15`: upgrade `SemanticResearchBrief` to nominate mandatory topic anchors, canonical books/works, key authors/hubs, disambiguation exclusions, and a domain profile; reject mixed-script mistranslations; support optional Wikidata/Wikipedia interlanguage anchor verification; and route providers by domain so irrelevant databases (e.g., PubMed on governance topics) are skipped.

## Requirements

- Write failing regression tests first (TDD) across `M05`, `M06`, `M10`, and `M15`.
- **M05 (`modules/M05_semantic_query_planner/src/m05_query_planner/`):**
  - Add frozen Pydantic models/types in `contracts.py` (stdlib + `pydantic` + `m02_runtime.contracts` ONLY — strictly obey module DAG, never import `M06` from `M05`!):
    - `DomainProfile = Literal["stem_biomed", "stem_cs_physics", "social_governance_business", "humanities", "general"]`
    - `CanonicalWorkHint(title: str, authors: tuple[str, ...] = (), work_kind: Literal["book", "paper", "standard", "website"] = "book", rationale: str = "")`
    - Optional backward-compatible fields on `BriefDraft` and `SemanticResearchBrief`:
      - `mandatory_anchors: tuple[str, ...] = ()`
      - `canonical_works: tuple[CanonicalWorkHint, ...] = ()`
      - `key_entities_and_hubs: tuple[str, ...] = ()`
      - `disambiguation_exclusions: tuple[str, ...] = ()`
      - `domain_profile: DomainProfile = "general"`
    - Minimal `InterlanguageResolver(Protocol)` (e.g. `resolve_labels(concept: str, languages: tuple[LanguageCode, ...]) -> Mapping[LanguageCode, str]`) injected optionally into `plan_brief(..., interlanguage_resolver: InterlanguageResolver | None = None)` so offline tests/selftests never hit live network while production callers can verify native terms via Wikimedia/Wikidata `langlinks`.
  - Upgrade `prompts.py` to request a 3-tier query granularity spectrum (short core anchor, facet-specific query, canonical work/author lookup), `mandatory_anchors`, `canonical_works`, `key_entities_and_hubs`, `disambiguation_exclusions`, and `domain_profile`.
  - Harden `queries.py` script validation so mixed-script corruption (e.g. `"社会okratia"` mixing Han + Latin letters inside one token, or Arabic characters inside Greek text) is rejected instead of passing `any(...)`.
- **M06 (`modules/M06_harvest_core/src/m06_harvest_core/`):**
  - Add backward-compatible optional fields to `HarvestQuery` (`mandatory_anchors: tuple[str, ...] = ()`, `canonical_work_queries: tuple[str, ...] = ()`, `domain_profile: Literal["stem_biomed", "stem_cs_physics", "social_governance_business", "humanities", "general"] = "general"`).
  - Add domain-aware provider routing in `harvest.py` so domain-restricted providers (`pubmed` outside `stem_biomed`/`general`; `stack_exchange` tech sites outside `stem_cs_physics`/`general`) are cleanly skipped with a `skipped_unconfigured` or `ok` (`candidate_count=0`, descriptive message) `ProviderStatus` and structured `RunLogger` event when incompatible with `query.domain_profile`.
- **M10 (`modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/`):**
  - Prioritize `brief.mandatory_anchors` as primary lexical anchors when present, and include `brief.disambiguation_exclusions` in the LLM scoring prompt (`prompts.py`) so false friends (e.g., biological tissue vs. organizational design) are penalized.
- **M15 (`modules/M15_pipeline_orchestrator/src/m15_pipeline/`):**
  - Wire `mandatory_anchors`, `canonical_works` (formatted as concise title/author lookup strings into `canonical_work_queries`), and `domain_profile` from `SemanticResearchBrief` into `harvest_query()` in `conversions.py`, plus an optional Wikimedia/Wikidata `InterlanguageResolver` adapter in `services.py` (gracefully returning `{}` on network/HTTP errors).
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `acceptance.golden.txt` unchanged in `M05`, `M06`, `M10`, and `M15`.

## Definition of Done

- [ ] TDD regression tests cover new `M05` schema/prompts/mixed-script rejection/interlanguage resolver hook, `M06` domain routing, `M10` mandatory anchors + disambiguation exclusions, and `M15` conversion wiring.
- [ ] `run.bat gate check M05`, `M06`, `M10`, `M15` -> `GATE: PASS`.
- [ ] `run.bat verify M05`, `M06`, `M10`, `M15` -> `ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U06.md` written in `M05`, `M06`, `M10`, and `M15` `agent-logs/` with fresh Source Tree Hashes.
