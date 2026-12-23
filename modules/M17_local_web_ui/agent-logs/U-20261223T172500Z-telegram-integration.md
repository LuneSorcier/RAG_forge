# Ticket

Telegram Fallback Sources Tab Integration Alongside Sociocracy v2 U01-U08 (M17)

# Summary

- Restored the **Sources: Telegram Fallback** tab (`#sources-telegram` and `/settings/sources/telegram`), `telegram_routes.py`, `static/telegram_source.js`, `static/favicon.svg`, `app.py`, `static/app.js`, and all Telegram settings/E2E tests cleanly alongside `U05` (language defaults/presets + Build Health Banner) and `U08` (Canonical Reading List + Attach Local PDF/EPUB).
- Merged `static/index.html` and `static/style.css` preserving zero comments, CSP compliance, J3 staging-guard invariants, and `tests/acceptance.golden.txt` unchanged.

# Files Changed

- `modules/M17_local_web_ui/src/m17_web_ui/app.py`
- `modules/M17_local_web_ui/src/m17_web_ui/telegram_routes.py`
- `modules/M17_local_web_ui/src/m17_web_ui/static/app.js`
- `modules/M17_local_web_ui/src/m17_web_ui/static/favicon.svg`
- `modules/M17_local_web_ui/src/m17_web_ui/static/index.html`
- `modules/M17_local_web_ui/src/m17_web_ui/static/style.css`
- `modules/M17_local_web_ui/src/m17_web_ui/static/telegram_source.js`
- `modules/M17_local_web_ui/tests/test_telegram_e2e_acceptance.py`
- `modules/M17_local_web_ui/tests/test_telegram_settings_flows.py`
- `modules/M17_local_web_ui/tests/test_telegram_settings_ui.py`

# Gate Result

GATE: PASS via `run.bat gate`

# Acceptance Result

M17 ACCEPTANCE: PASS via `run.bat verify M17`

# Source Tree Hash

58e859115685ab5f2c683d07cb45137a0024e62105c0c9320db17933fa8a34cb

# Open Issues

None.
