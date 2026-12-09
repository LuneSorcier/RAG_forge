# 02: M02 Runtime Config and Observability

Status: ready-for-agent
Blocked by: 01
Golden SHA-256: 016bc8322f5316725b6e8a41dffd4bc6fa5a69f1796f919991ee02f1fcd5c0c0

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M02 — Runtime Config and Observability". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Opens an explicit `RuntimeContext` providing portable relative paths, typed config and redacted secret I/O, per-run JSONL logging, clock, cancellation, and shared multilingual vocabulary.

- **Rules:** - **Paths:** folder names are fixed in code and are not configurable.
  - **Concurrent processes:** each process writes its own log file, and the `_secret` lookup never logs values.

## Interface

- **Folder:** `modules/M02_runtime_config_and_observability/`, package `m02_runtime`
- **Depends On:** none (runtime libraries: pydantic, ruamel.yaml, anyascii).
- **Input Contract:** `RuntimeOpenRequest(repo_root: Path, process_kind: Literal["cli", "web", "mcp", "selftest"], cache_root: Path | None = None)`. When `cache_root` is set, `models_dir` and `browsers_dir` are placed under it instead of `repo_root/.runtime`.
- **Output Contract:** - **Entry functions:**
    - `api.open_runtime(request: RuntimeOpenRequest) -> AbstractContextManager[RuntimeContext]` (closes the log on exit)
    - `api.write_section(context: RuntimeContext, name: str, value: BaseModel) -> None`, which rewrites only that section
    - `api.write_secret(context: RuntimeContext, name: str, value: SecretStr) -> None`
  - **`RuntimeContext`** (frozen dataclass):
    - fields: `run_id: RunId`, `job_id: str | None`, `paths: PortablePaths`, `logger: RunLogger`, `cancel: CancelToken`, `clock: Clock`
    - `section[T: BaseModel](name: str, model: type[T]) -> T`: dotted names are nested keys in `config/runtime_config.yaml`
    - `secret(name: str) -> SecretStr | None`: `None` when the value is missing or empty
    - `read_config_file[T: BaseModel](path: Path, model: type[T]) -> T | None`: YAML files inside `config/` only; `None` when the file is absent
    - `read_config_mapping(path: Path) -> dict[str, JsonValue] | None` and `read_config_text(path: Path) -> str | None`: the raw YAML mapping or the UTF-8 text of a file inside `config/`; `None` when the file is absent
    - `for_job(job_kind: str) -> RuntimeContext`: the same run, with a new `job_id` and a fresh `CancelToken`
  - **`PortablePaths`** (frozen dataclass, 15 `Path` fields):
    - `repo_root: Path`
    - settings files: `config_dir: Path`, `runtime_config_file: Path`, `secrets_file: Path`, `extended_sources_config_file: Path`, `extended_sources_mirrors_file: Path`, `selectors_manifest_file: Path`, `selectors_local_file: Path`
    - runtime folders: `runtime_dir: Path`, `locks_dir: Path`, `models_dir: Path`, `browsers_dir: Path`, `staging_dir: Path`, `knowledge_bases_dir: Path`, `app_runtime_logs_dir: Path`
  - **Logging:** `RunLogger.event(module_id: str, level: Literal["INFO", "WARNING", "ERROR"], event: str, payload: Mapping[str, str | int | float | bool | None]) -> None`.
  - **Cancellation:** `CancelToken` with `cancel() -> None`, `is_cancelled() -> bool` and `raise_if_cancelled() -> None` (raises `Cancelled`).
  - **Clock:** `Clock` Protocol (`now_utc() -> datetime`, `monotonic() -> float`, `sleep(seconds: float) -> None`), with adapters `SystemClock` and `FakeClock`.
  - **Helpers:** `slugify(text: str, max_length: int = 72) -> str`, `char_script(ch: str) -> ScriptName | None` and `dominant_script(text: str) -> ScriptName | None`, plus the vocabulary in Shared Definitions.
  - **Errors:** `ConfigInvalid(section: str, field: str, message: str)` (message `<section>.<field> <problem>`) and `Cancelled(Exception)`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M02 ACCEPTANCE: PASS (11/11 checks)`.

- **Command:** `run.bat verify M02`.
- **Checks (11):**
  1. `[PASS] All 14 runtime paths are inside the app folder`
  2. `[PASS] After copying the app to another folder, every path follows the new location`
  3. `[PASS] Depth Profiles: Quick 15, Standard 40, Deep 100, Mariana Deep 250 sources, with 7, 20, 50 and 125 reserves`
  4. `[PASS] A settings file with a wrong value is refused with a message naming the setting and the problem`
  5. `[PASS] A saved key is written to config/secrets.env and read back unchanged`
  6. `[PASS] Two programs logging at the same time wrote 2 separate log files`
  7. `[PASS] The folder name for "Sistemas Híbridos de Busca: RAG offline!" is sistemas-hibridos-de-busca-rag-offline`
  8. `[PASS] The folder name for "北亰" is beijing, spelled in Latin letters instead of a code`
  9. `[PASS] The writing systems of "Поиск", "検索する", "بحث", "खोज" and "ค้นหา" are recognised as Cyrillic, Japanese, Arabic, Devanagari and Thai`
  10. `[PASS] All automated tests of this module passed`
  11. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M02 ACCEPTANCE: PASS (11/11 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** open the printed log file and search for `sk-TEST`. There are 0 matches.

## Definition of done

- [ ] First step: run `run.bat gate new-module M02 runtime_config_and_observability`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M02_runtime_config_and_observability/tests/acceptance.golden.txt`. `run.bat verify M02` refuses to run if that file changes.
- [ ] `run.bat gate check M02` ends with `GATE: PASS`.
- [ ] `run.bat verify M02` ends with `M02 ACCEPTANCE: PASS (11/11 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M02_runtime_config_and_observability/agent-logs/02-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M02`.

## Comments
