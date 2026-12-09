# Zero-Comment Static Gate and Strict Module Folder Isolation

Status: accepted

Every feature module lives exclusively in `modules/MXX_<slug>/{src,tests,agent-logs}/`, may import only strictly earlier modules through their public interfaces, and must pass a zero-tolerance static gate banning 100% of `#` comments and Python docstrings across all `.py` files as well as comments across `.yaml`, `.toml`, `.bat`, and `.sh` files (with the sole exception of line-1 `#!/usr/bin/env bash` in `run.sh`).

## Considered Options

- **Inline Suppression Escape Hatch:** Allowing `# noqa` or `# type: ignore` pragmas vs. banning 100% of `tokenize.COMMENT` tokens. Banning all `#` tokens eliminates silent quality erosion and forces clean types and explicit tool configuration in `pyproject.toml`.
- **Docstrings:** Allowing triple-quoted docstrings vs. banning AST `Expr(Constant(str))` docstrings. Banning docstrings keeps every source file strictly self-documenting through explicit naming and strict static typing while minimizing file size.
- **Top-Level Package Tree vs. Isolated `modules/MXX_<slug>/`:** Enforcing folder isolation and AST import-graph checks prevents cross-module coupling and keeps each module independently replaceable and verifiable by a non-coding operator.

## Consequences

- `M01_quality_gate_and_workspace_guard` must be implemented first and run before accepting any change in `M02` through `M13`.
- Any prose explanation belongs in `GLOSSARY.md`, `docs/adr/`, `.scratch/`, or per-module `agent-logs/`, never inside source or config files.

## Amendment (2026-12-08, architecture audit)

- **Module count:** the gate now covers `M02` through `M18`.
- **Scan scope:** comments are banned in `.py`, `.pyi`, `.yaml`/`.yml`, `.toml`, `.env`, `.bat`, `.cmd`, `.ps1`, `.sh`, `.command`, `.html`, `.css` and `.js`. A line-1 `#!/usr/bin/env bash` is allowed in `run.sh` and `run.command`.
- **Type checker:** mypy strict is the only one. With no inline suppression allowed, two strict checkers would leave agents stuck wherever they disagree.
- **Readability limits replace comments:** complexity at most 8, at most 5 arguments, functions at most 40 lines, files at most 300 lines, and a formatter check.
- **Intent channels:** names, types, `Field(description=...)`, explicit `description=` on MCP tools and web routes, GLOSSARY.md, ADRs, and agent logs.
- **Import discipline:** each module declares its imports in its own `pyproject.toml`, and exposes only `contracts` and `api`. Dynamic imports are banned (see ADR-0005).
