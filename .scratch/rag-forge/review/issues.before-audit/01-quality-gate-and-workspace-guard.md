# 01: M01 Quality Gate and Workspace Guard

**What to build:** A standalone static-verification module and CLI that guarantees every Poka-Yoke architectural invariant across the repository before any feature work is accepted: zero `#` comments and zero Python docstrings across all Python sources, zero comments in configuration and script files (allowing only the POSIX line-1 bash shebang in the Unix launcher), strict module folder isolation with acyclic prior-module-only imports, and unified Ruff, Pyright, and Mypy enforcement.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Running the quality gate against a clean module reports pass with exit code 0 across comment scan, docstring scan, folder-isolation import graph check, Ruff, Pyright, and Mypy.
- [ ] Introducing a single `#` comment, `# noqa`, `# type: ignore`, or triple-quoted docstring in any Python file causes the gate to fail with non-zero exit code and exact line/rule diagnostics.
- [ ] Introducing a comment in any YAML, TOML, or batch file causes the gate to fail, while a line-1 POSIX bash shebang in the Unix launcher passes.
- [ ] Introducing an import from a later module or a non-public internal submodule across module boundaries causes the import-graph guard to fail with an explicit violation report.
- [ ] The module itself passes its own zero-comment, zero-docstring, strict-typing, and folder-isolation checks cleanly, and records its work summary in its per-module agent log directory.
