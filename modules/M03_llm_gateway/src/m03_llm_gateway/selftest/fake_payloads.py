import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ScriptedCompletion:
    content: str | None = None
    status_code: int = 200
    model: str = "local-test-model"
    delay_seconds: float = 0.0
    echo_auth_in_error: bool = False
    empty_choices: bool = False
    content_type: str = "application/json"
    raw_body: bytes | None = None
    error_message: str | None = None
    extra_headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ScriptedModelsResponse:
    status_code: int = 200
    model: str = "local-test-model"
    delay_seconds: float = 0.0
    echo_auth_in_error: bool = False
    content_type: str = "application/json"
    raw_body: bytes | None = None


def build_error_payload(
    authorization: str | None,
    *,
    echo_auth: bool,
    error_message: str | None = None,
) -> bytes:
    if echo_auth and error_message is not None:
        message = f"Rejected authorization {authorization}: {error_message}"
    elif echo_auth:
        message = f"Rejected authorization {authorization}"
    elif error_message is not None:
        message = error_message
    else:
        message = "Upstream failure"
    return json.dumps({"error": {"message": message}}).encode("utf-8")


def parse_ping_model(body_text: str) -> str | None:
    try:
        parsed: object = json.loads(body_text)
    except ValueError:
        return None
    is_ping = (
        isinstance(parsed, dict)
        and parsed.get("max_tokens") == 1
        and parsed.get("messages") == [{"role": "user", "content": "ping"}]
    )
    model = parsed.get("model") if isinstance(parsed, dict) else None
    return model if is_ping and isinstance(model, str) else None


def build_completion_payload(scripted: ScriptedCompletion, index: int) -> bytes:
    choices: list[dict[str, object]] = []
    if not scripted.empty_choices:
        choices.append(
            {
                "index": 0,
                "message": {"role": "assistant", "content": scripted.content},
                "finish_reason": "stop",
            }
        )
    body = {
        "id": f"chatcmpl-local-{index}",
        "object": "chat.completion",
        "created": 1700000000,
        "model": scripted.model,
        "choices": choices,
    }
    return json.dumps(body).encode("utf-8")


def build_models_payload(model_name: str) -> bytes:
    body = {
        "object": "list",
        "data": [
            {
                "id": model_name,
                "object": "model",
                "created": 1700000000,
                "owned_by": "local",
            }
        ],
    }
    return json.dumps(body).encode("utf-8")
