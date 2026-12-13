import re

from m16_cli.selftest.lab import CliLab, SelfTestCheck, loopback_llm_server, verdict

INIT_SENTENCE: str = '"init" with test answers saved the settings and never printed the API key'
DOCTOR_SENTENCE: str = '"doctor" printed one OK or MISSING line for each of the 7 requirements'
INVALID_DEPTH_SENTENCE: str = (
    '"build" with the depth "huge" is refused with '
    '"depth must be quick, standard, deep or mariana_deep"'
)
UNKNOWN_LANG_SENTENCE: str = (
    '"build" with the language "xx" is refused with "unknown language code: xx"'
)
INIT_TEST_KEY: str = "sk-M16-INIT-TEST-456"
DOCTOR_LINE_PATTERN: re.Pattern[str] = re.compile(r"^[1-7]\.\s+(OK|MISSING)\s+([a-z_]+):")
DOCTOR_NAMES: frozenset[str] = frozenset(
    {
        "python_runtime",
        "sqlite_fulltext",
        "sqlite_vector",
        "embedding_model",
        "ocr_models",
        "ai_service",
        "staging_empty",
    }
)


def check_init_saves_and_hides_key(lab: CliLab) -> SelfTestCheck:
    with loopback_llm_server() as base_url:
        out = lab.run(
            ["init"],
            stdin_text=f"custom\n{base_url}\ntest-cli-model\n",
            secret_reader=lambda _prompt: INIT_TEST_KEY,
        )
    cfg = lab.context.read_config_mapping(lab.context.paths.runtime_config_file) or {}
    llm_raw = cfg.get("llm")
    llm_cfg = llm_raw if isinstance(llm_raw, dict) else {}
    saved_secret = lab.context.secret("RAG_FORGE_LLM_API_KEY")
    secret_ok = saved_secret is not None and saved_secret.get_secret_value() == INIT_TEST_KEY
    key_printed = INIT_TEST_KEY in out.text
    last = out.lines[-1] if out.lines else ""
    actual = (
        f"exit={out.exit_code} url_ok={llm_cfg.get('base_url') == base_url} "
        f"model_ok={llm_cfg.get('model') == 'test-cli-model'} secret_ok={secret_ok} "
        f"key_printed={key_printed} last={last}"
    )
    expected = (
        "exit=0 url_ok=True model_ok=True secret_ok=True key_printed=False last=status: completed"
    )
    return verdict(INIT_SENTENCE, expected, actual)


def check_doctor_seven_requirements(lab: CliLab) -> SelfTestCheck:
    out = lab.run(["doctor"])
    found: set[str] = set()
    for line in out.lines:
        match = DOCTOR_LINE_PATTERN.match(line)
        if match is not None:
            found.add(match.group(2))
    last = out.lines[-1] if out.lines else ""
    actual = f"exit={out.exit_code} count={len(found)} complete={found == DOCTOR_NAMES} last={last}"
    return verdict(DOCTOR_SENTENCE, "exit=0 count=7 complete=True last=status: completed", actual)


def check_invalid_depth_refused(lab: CliLab) -> SelfTestCheck:
    out = lab.run(["build", "--prompt", "Offline Hybrid RAG", "--depth", "huge"])
    has_msg = "depth must be quick, standard, deep or mariana_deep" in out.text
    last = out.lines[-1] if out.lines else ""
    actual = f"exit={out.exit_code} has_msg={has_msg} last={last}"
    return verdict(INVALID_DEPTH_SENTENCE, "exit=1 has_msg=True last=status: failed", actual)


def check_unknown_language_refused(lab: CliLab) -> SelfTestCheck:
    out = lab.run(["build", "--prompt", "Offline Hybrid RAG", "--languages", "xx"])
    has_msg = "unknown language code: xx" in out.text
    last = out.lines[-1] if out.lines else ""
    actual = f"exit={out.exit_code} has_msg={has_msg} last={last}"
    return verdict(UNKNOWN_LANG_SENTENCE, "exit=1 has_msg=True last=status: failed", actual)
