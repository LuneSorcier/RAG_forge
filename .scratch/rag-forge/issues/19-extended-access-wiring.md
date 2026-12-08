# 19: Extended Access Wiring (M15 declares M12)

Status: needs-info
Blocked by: 12, 15
Golden SHA-256: f67cf79691ecb14208f3d44ebb954b24ac5440742c804ab8d1a83aaa20eb1c48

**Source of truth:** `.scratch/rag-forge/spec.md`, section "Follow-up ticket 19 — Wire Extended Access into the pipeline", plus the M12 and M15 sections. Where this ticket and the spec differ, the spec wins.

**Why needs-info:** Waiting for the owner's decision on risk R-10 (extended access terms and authorization). If the owner removes M12 from v1, close this ticket as `wontfix`.

**Owner step when this ticket becomes ready-for-agent:** copy the Golden SHA-256 line above into ticket 15 in place of its own line. The judge always reads a module's hash from the ticket with the module's number.

## What to build

Wire M12 into the pipeline so that M15 can find download links through configured Extended Source Endpoints.

- Add `m12-extended-access` to M15's `pyproject.toml` dependencies.
- When `config/extended_sources_config.yaml` is enabled, M15 builds M12's adapter with an `OperatorHandoff` that converts to and from M15's `OperatorPrompt`. Otherwise it keeps `NoExtendedAccess`.
- Run `check_endpoints` at build start, and log its warnings.
- Add `browser` to the doctor checks and `install_browser` to provisioning.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M15 ACCEPTANCE: PASS (18/18 checks)`.

- **Command:** `run.bat verify M15`
- **Checks (18):**
  1. `[PASS] Full-Auto demo build finished: 5 saved, 1 rejected (web login page), status completed`
  2. `[PASS] The reserve source replaced the rejected one`
  3. `[PASS] Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded (3 saved, 1 rejected)`
  4. `[PASS] The build was stopped after 2 sources were saved; the resumed build skipped those 2, processed the remaining 4 (3 saved, 1 rejected), and saved no source twice`
  5. `[PASS] Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw file left`
  6. `[PASS] With the real embedding model, a cooking text is rejected as off-topic and a RAG paper is accepted`
  7. `[PASS] Building a pack that already exists is refused with "This pack already exists. Use resume to continue it."`
  8. `[PASS] In the sign-in demo, Full-Auto defers the source that needs the operator and lists it at the end`
  9. `[PASS] In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" the source is saved`
  10. `[PASS] The run log contains events from every step: plan, harvest, rank, download, extract, store`
  11. `[PASS] Searching the demo pack for "hybrid search" returns at least 1 result with title and page`
  12. `[PASS] The health check lists 7 requirements, each marked OK or MISSING`
  13. `[PASS] With extended access configured for the test portal, a source with no open link is downloaded through it`
  14. `[PASS] An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml" and the build goes on with open sources`
  15. `[PASS] The health check also lists the automation browser`
  16. `[PASS] All automated tests of this module passed`
  17. `[PASS] The run log has entries from this module and does not contain the test key`
  18. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
- **Final line:** `M15 ACCEPTANCE: PASS (18/18 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] Before writing code, `modules/M15_pipeline_orchestrator/tests/acceptance.golden.txt` is replaced by the 18 sentences above, in this order. Their SHA-256 matches the Golden SHA-256 line of this ticket.
- [ ] `run.bat gate check M15` ends with `GATE: PASS`.
- [ ] `run.bat verify all` passes for every built module.
- [ ] A new entry `modules/M15_pipeline_orchestrator/agent-logs/19-<UTC yyyymmddThhmmssZ>.md` has the seven headings and a current Source Tree Hash.

## Comments
