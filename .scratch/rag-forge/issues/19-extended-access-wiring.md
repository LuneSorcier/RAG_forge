# 19: Extended Access Wiring (M15 declares M12)

Status: ready-for-agent
Blocked by: 12, 15
Golden SHA-256: df9f614022f3dbc7a64a004453423a0c5c0d88ab6960827886d1f4ad79b04535

**Source of truth:** `.scratch/rag-forge/spec.md`, section "Follow-up ticket 19 — Wire Extended Access into the pipeline", plus the M12 and M15 sections. Where this ticket and the spec differ, the spec wins.

**Scope note:** Risk R-10 was decided by the owner on 2026-12-08: M12 stays in v1 as an optional, pattern-agnostic layer, fully inactive until an endpoint `base_url` is filled in.

**Owner step when work on this ticket starts (after ticket 15 is accepted):** copy the Golden SHA-256 line above into ticket 15 in place of its own line. The judge always reads a module's hash from the ticket with the module's number.

## What to build

Wire M12 into the pipeline so that M15 can find download links through configured Extended Source Endpoints.

- Add `m12-extended-access` to M15's `pyproject.toml` dependencies.
- When M12's `api.is_configured(context)` is true, M15 builds M12's adapter with an `OperatorHandoff` that converts to and from M15's `OperatorPrompt`. Otherwise it injects `NoExtendedAccess` and never calls M12 again in that run.
- Run `check_endpoints` at build start, pass its reports to `build_extended_access`, and emit each warning as a `WarningRaised` event and a log entry.
- Add `"browser"` to the `DoctorCheck.name` literal and the doctor checks, and `install_browser` to provisioning.
- Precondition: run `run.bat m12 install-browser` once before `run.bat verify M15` (required because `provision` only installs Chromium when extended access is configured). Check 13 ("7 requirements") runs with the shipped example config, where extended access is not configured.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M15 ACCEPTANCE: PASS (19/19 checks)`.

- **Command:** `run.bat verify M15`
- **Checks (19):**
  1. `[PASS] Full-Auto demo build finished: 5 saved, 1 rejected (web login page), status completed`
  2. `[PASS] The reserve source replaced the rejected one`
  3. `[PASS] Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded (3 saved, 1 rejected)`
  4. `[PASS] The build was stopped after 2 sources were saved; the resumed build skipped those 2, processed the remaining 4 (3 saved, 1 rejected), and saved no source twice`
  5. `[PASS] Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw file left`
  6. `[PASS] With the real embedding model, a cooking text is rejected as off-topic and a RAG paper is accepted`
  7. `[PASS] With the real embedding model, a Japanese paper about retrieval-augmented generation is accepted for an English brief`
  8. `[PASS] Building a pack that already exists is refused with "This pack already exists. Use resume to continue it."`
  9. `[PASS] In the sign-in demo, Full-Auto defers the source that needs the operator and lists it at the end`
  10. `[PASS] In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" the source is saved`
  11. `[PASS] The run log contains events from every step: plan, harvest, rank, download, extract, store`
  12. `[PASS] Searching the demo pack for "hybrid search" returns at least 1 result with title and page`
  13. `[PASS] The health check lists 7 requirements, each marked OK or MISSING`
  14. `[PASS] With extended access configured for the test portal, a source with no open link is downloaded through it`
  15. `[PASS] An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml" and the build goes on with open sources`
  16. `[PASS] The health check also lists the automation browser`
  17. `[PASS] All automated tests of this module passed`
  18. `[PASS] The run log has entries from this module and does not contain the test key`
  19. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
- **Final line:** `M15 ACCEPTANCE: PASS (19/19 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] Before writing code, `modules/M15_pipeline_orchestrator/tests/acceptance.golden.txt` is replaced by the exact 19 `[PASS] <sentence>` lines above, one per line in this order with LF line endings and a single trailing LF. Their SHA-256 matches the Golden SHA-256 line of this ticket.
- [ ] `run.bat gate check M15` ends with `GATE: PASS`.
- [ ] `run.bat verify all` passes for every built module.
- [ ] A new entry `modules/M15_pipeline_orchestrator/agent-logs/19-<UTC yyyymmddThhmmssZ>.md` has the seven headings and a current Source Tree Hash.

## Comments
