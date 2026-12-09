from collections.abc import Callable

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext, write_section
from m02_runtime.contracts import ConfigInvalid
from m03_llm_gateway.contracts import (
    CompletionRequest,
    LlmGateway,
    LlmInvalidOutput,
    LlmSettings,
    LlmUnavailable,
)
from m03_llm_gateway.openai_gateway import OpenAiCompatibleGateway, build_gateway
from m03_llm_gateway.selftest.fake_server import (
    DEFAULT_SERVER_MODEL,
    LocalOpenAiServer,
    ScriptedCompletion,
    ScriptedModelsResponse,
    allocate_closed_port,
)

VALID_SENTENCE: str = "A valid answer comes back as typed data in 1 attempt"
RETRY_SENTENCE: str = "An invalid answer is retried and accepted on attempt 2"
EXHAUSTED_SENTENCE: str = (
    'Three invalid answers stop with "AI service returned invalid output after 3 attempts"'
)
UNREACHABLE_SENTENCE: str = (
    'An unreachable AI service is given up within 5 seconds with "AI service not reachable"'
)
NO_KEY_LEAK_SENTENCE: str = "The API key appears in no log line and no error message"
EXPECTED_INVALID_MESSAGE: str = "AI service returned invalid output after 3 attempts"
EXPECTED_UNREACHABLE_MESSAGE: str = "AI service not reachable"
UNREACHABLE_DEADLINE_SECONDS: float = 5.0
PROBE_SECRET_NAME: str = "RAG_FORGE_LLM_API_KEY"


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


class ProbeVerdict(BaseModel, frozen=True, extra="forbid"):
    topic: str = Field(description="Topic identified by the model")
    confidence: float = Field(description="Confidence score between 0 and 1")


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        ConfigInvalid,
        LlmUnavailable,
        LlmInvalidOutput,
    ) as err:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(err).__name__}: {err}",
        )


def _close_gateway(gateway: LlmGateway) -> None:
    if isinstance(gateway, OpenAiCompatibleGateway):
        gateway.close()


def _configure_server_endpoint(
    context: RuntimeContext,
    base_url: str,
    timeout_seconds: int = 5,
) -> LlmGateway:
    settings = LlmSettings(
        base_url=base_url,
        model=DEFAULT_SERVER_MODEL,
        timeout_seconds=timeout_seconds,
        max_attempts=3,
    )
    write_section(context, "llm", settings)
    return build_gateway(context)


def check_valid_answer(context: RuntimeContext, server: LocalOpenAiServer) -> SelfTestCheck:
    server.reset_script(
        (ScriptedCompletion(content='{"topic": "hybrid retrieval", "confidence": 0.92}'),)
    )
    gateway = _configure_server_endpoint(context, server.base_url)
    try:
        result = gateway.complete(
            CompletionRequest(system_prompt="Classify topic.", user_prompt="Hybrid retrieval"),
            ProbeVerdict,
        )
        ping_ok = gateway.ping()
    finally:
        _close_gateway(gateway)
    expected_value = ProbeVerdict(topic="hybrid retrieval", confidence=0.92)
    passed = result.value == expected_value and result.attempts_used == 1 and ping_ok
    actual = f"value={result.value.model_dump()}, attempts={result.attempts_used}, ping={ping_ok}"
    return SelfTestCheck(
        sentence=VALID_SENTENCE,
        passed=passed,
        expected="ProbeVerdict in 1 attempt with ping=True",
        actual=actual,
    )


def check_retry_succeeds(context: RuntimeContext, server: LocalOpenAiServer) -> SelfTestCheck:
    server.reset_script(
        (
            ScriptedCompletion(content="not valid json"),
            ScriptedCompletion(
                content='```json\n{"topic": "vector index", "confidence": 0.88}\n```'
            ),
        )
    )
    gateway = _configure_server_endpoint(context, server.base_url)
    try:
        result = gateway.complete(
            CompletionRequest(system_prompt="Classify topic.", user_prompt="Vector index"),
            ProbeVerdict,
        )
    finally:
        _close_gateway(gateway)
    expected_value = ProbeVerdict(topic="vector index", confidence=0.88)
    passed = result.value == expected_value and result.attempts_used == 2
    return SelfTestCheck(
        sentence=RETRY_SENTENCE,
        passed=passed,
        expected="ProbeVerdict on attempt 2",
        actual=f"value={result.value.model_dump()}, attempts={result.attempts_used}",
    )


def check_three_invalid_stop(context: RuntimeContext, server: LocalOpenAiServer) -> SelfTestCheck:
    server.reset_script(
        (
            ScriptedCompletion(content="broken"),
            ScriptedCompletion(content='{"topic": "missing-confidence"}'),
            ScriptedCompletion(content='{"topic": 42, "confidence": "invalid"}'),
        )
    )
    gateway = _configure_server_endpoint(context, server.base_url)
    actual_message = "no error raised"
    attempts_used = 0
    try:
        gateway.complete(
            CompletionRequest(system_prompt="Classify topic.", user_prompt="Invalid replies"),
            ProbeVerdict,
        )
    except LlmInvalidOutput as error:
        actual_message = str(error)
        attempts_used = error.attempts_used
    finally:
        _close_gateway(gateway)
    passed = actual_message == EXPECTED_INVALID_MESSAGE and attempts_used == 3
    return SelfTestCheck(
        sentence=EXHAUSTED_SENTENCE,
        passed=passed,
        expected=f"{EXPECTED_INVALID_MESSAGE} (attempts=3)",
        actual=f"{actual_message} (attempts={attempts_used})",
    )


def check_unreachable_within_five_seconds(context: RuntimeContext) -> SelfTestCheck:
    closed_port = allocate_closed_port()
    gateway = _configure_server_endpoint(
        context,
        f"http://127.0.0.1:{closed_port}/v1",
        timeout_seconds=120,
    )
    started = context.clock.monotonic()
    actual_message = "no error raised"
    try:
        gateway.complete(
            CompletionRequest(system_prompt="Classify topic.", user_prompt="Unreachable"),
            ProbeVerdict,
        )
    except LlmUnavailable as error:
        actual_message = str(error)
    finally:
        elapsed = context.clock.monotonic() - started
        _close_gateway(gateway)
    passed = (
        actual_message == EXPECTED_UNREACHABLE_MESSAGE and elapsed < UNREACHABLE_DEADLINE_SECONDS
    )
    return SelfTestCheck(
        sentence=UNREACHABLE_SENTENCE,
        passed=passed,
        expected=f"{EXPECTED_UNREACHABLE_MESSAGE} in <5.0s",
        actual=f"{actual_message} in {elapsed:.2f}s",
    )


def check_api_key_not_leaked(context: RuntimeContext, server: LocalOpenAiServer) -> SelfTestCheck:
    secret = context.secret(PROBE_SECRET_NAME)
    secret_value = secret.get_secret_value() if secret is not None else ""
    server.reset_script(
        (ScriptedCompletion(status_code=401, echo_auth_in_error=True),),
        models_response=ScriptedModelsResponse(status_code=401, echo_auth_in_error=True),
    )
    gateway = _configure_server_endpoint(context, server.base_url)
    error_text = ""
    try:
        ping_ok = gateway.ping()
        try:
            gateway.complete(
                CompletionRequest(system_prompt="Classify topic.", user_prompt="Auth check"),
                ProbeVerdict,
            )
        except LlmUnavailable as error:
            error_text = f"{error} | {error!r} | {error.__cause__!r} | {error.__context__!r}"
    finally:
        _close_gateway(gateway)
    log_files = sorted(context.paths.app_runtime_logs_dir.rglob("*.jsonl"))
    combined_logs = "\n".join(item.read_text(encoding="utf-8") for item in log_files)
    key_in_error = bool(secret_value) and secret_value in error_text
    key_in_logs = bool(secret_value) and secret_value in combined_logs
    passed = bool(secret_value) and not ping_ok and not key_in_error and not key_in_logs
    return SelfTestCheck(
        sentence=NO_KEY_LEAK_SENTENCE,
        passed=passed,
        expected="secret present, ping=False, key_in_error=False, key_in_logs=False",
        actual=(
            f"secret_present={bool(secret_value)}, ping={ping_ok}, "
            f"key_in_error={key_in_error}, key_in_logs={key_in_logs}"
        ),
    )
