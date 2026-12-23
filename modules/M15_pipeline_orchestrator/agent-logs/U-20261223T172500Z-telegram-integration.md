# Ticket

Telegram Fallback Integration Alongside Sociocracy v2 U01-U08 (M15)

# Summary

- Restored Telegram extended-access wiring (`api.py`, `doctor.py`, `extended.py`, `selftest/checks_extended.py`, `tests/test_extended_fallback_order.py`, `tests/test_telegram_doctor.py`) cleanly alongside all `sociocracy-v2` updates (`U05`-`U08`).
- Merged `close_extended(extended)` cleanup in `build_flow.py` and `resume_flow.py` and forwarded `authors` and `publication_year` on `AcquisitionTarget` in `conversions.py` while preserving J3 staging-guard invariants, Build Health diagnostics, Canonical Reading List, and Local File Import.

# Files Changed

- `modules/M15_pipeline_orchestrator/src/m15_pipeline/api.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/build_flow.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/conversions.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/doctor.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/extended.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/resume_flow.py`
- `modules/M15_pipeline_orchestrator/src/m15_pipeline/selftest/checks_extended.py`
- `modules/M15_pipeline_orchestrator/tests/test_extended_fallback_order.py`
- `modules/M15_pipeline_orchestrator/tests/test_telegram_doctor.py`

# Gate Result

GATE: PASS via `run.bat gate`

# Acceptance Result

M15 ACCEPTANCE: PASS via `run.bat verify M15`

# Source Tree Hash

31231a5cff6fc44107f57ba230deabef7ad72fcab4b0cd2b4d5414270fc57f09

# Open Issues

None.
