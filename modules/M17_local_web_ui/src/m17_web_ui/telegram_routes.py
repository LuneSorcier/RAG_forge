from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.params import Depends as DependsParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from m15_pipeline.api import (
    TelegramApiError,
    TelegramSettingsManagerProtocol,
    TelegramSourceError,
)
from m17_web_ui.security import post_guard, read_guard
from m17_web_ui.services import WebServices


class TelegramTargetInput(BaseModel, frozen=True, extra="forbid"):
    handle: str = Field(description="Telegram bot username or group chat ID")
    kind: Literal["bot", "group"] = Field(default="bot", description="Target kind")
    enabled: bool = Field(default=True, description="Whether target is enabled")


class TelegramSendCodePayload(BaseModel, frozen=True, extra="forbid"):
    api_id: int | str = Field(description="Telegram application numeric API ID")
    api_hash: SecretStr | None = Field(default=None, description="Telegram 32-hex API hash")
    phone: str = Field(description="Phone number in E.164 format")


class TelegramVerifyPayload(BaseModel, frozen=True, extra="forbid"):
    code: SecretStr | None = Field(default=None, description="Telegram login code")
    password: SecretStr | None = Field(default=None, description="Telegram 2FA password")


class TelegramTestPayload(BaseModel, frozen=True, extra="forbid"):
    targets: tuple[TelegramTargetInput, ...] | None = Field(
        default=None, description="Optional target handles to test"
    )


class TelegramSavePayload(BaseModel, frozen=True, extra="forbid"):
    enabled: bool = Field(description="Enable or disable Telegram fallback")
    targets: tuple[TelegramTargetInput, ...] = Field(
        default=(), description="Ordered Telegram bot or group handles"
    )
    supported_identifiers: tuple[str, ...] = Field(
        default=("doi", "isbn", "title"),
        description="Identifier kinds enabled for Telegram search",
    )


def _error_json(error: TelegramApiError) -> JSONResponse:
    detail: object = (
        [{"field": field, "message": message} for field, message in error.field_errors]
        if error.field_errors
        else error.message
    )
    body: dict[str, object] = {"detail": detail, **dict(error.extra)}
    return JSONResponse(body, status_code=error.status_code)


def _target_dicts(items: tuple[TelegramTargetInput, ...]) -> list[dict[str, object]]:
    return [{"handle": item.handle, "kind": item.kind, "enabled": item.enabled} for item in items]


async def _run_manager_json(action: Callable[[], Awaitable[dict[str, object]]]) -> Response:
    try:
        data = await action()
    except TelegramApiError as error:
        return _error_json(error)
    except TelegramSourceError as error:
        return JSONResponse({"detail": str(error)}, status_code=400)
    return JSONResponse(data, status_code=200)


def _register_auth_routes(
    router: APIRouter,
    manager: TelegramSettingsManagerProtocol,
    write_deps: Sequence[DependsParam],
) -> None:
    @router.post(
        "/login/send-code",
        description="Validate Telegram credentials and request a login code.",
        dependencies=write_deps,
    )
    async def send_code(payload: TelegramSendCodePayload) -> Response:
        raw_hash = payload.api_hash.get_secret_value() if payload.api_hash is not None else None
        return await _run_manager_json(
            lambda: manager.send_code(payload.api_id, raw_hash, payload.phone)
        )

    @router.post(
        "/login/verify",
        description="Verify a Telegram login code or two-step verification password.",
        dependencies=write_deps,
    )
    async def verify_login(payload: TelegramVerifyPayload) -> Response:
        raw_code = payload.code.get_secret_value() if payload.code is not None else None
        raw_pass = payload.password.get_secret_value() if payload.password is not None else None
        return await _run_manager_json(lambda: manager.verify(raw_code, raw_pass))

    @router.post(
        "/sign-out",
        description="Clear the stored Telegram session while preserving credentials and targets.",
        dependencies=write_deps,
    )
    async def sign_out_route() -> Response:
        async def _sign_out() -> dict[str, object]:
            return (await manager.sign_out()).model_dump(mode="json")

        return await _run_manager_json(_sign_out)


def _register_config_routes(
    router: APIRouter,
    manager: TelegramSettingsManagerProtocol,
    write_deps: Sequence[DependsParam],
) -> None:
    @router.post(
        "/test",
        description="Test connectivity to the primary Telegram bot or group handle.",
        dependencies=write_deps,
    )
    async def test_connection_route(payload: TelegramTestPayload) -> Response:
        raw_targets = _target_dicts(payload.targets) if payload.targets is not None else None

        async def _run_test() -> dict[str, object]:
            return (await manager.test_connection(raw_targets)).model_dump(mode="json")

        return await _run_manager_json(_run_test)

    @router.post(
        "/save",
        description="Save Telegram fallback settings and sync extended sources config.",
        dependencies=write_deps,
    )
    async def save_settings_route(payload: TelegramSavePayload) -> Response:
        return await _run_manager_json(
            lambda: manager.save(
                enabled=payload.enabled,
                targets=_target_dicts(payload.targets),
                supported_identifiers=payload.supported_identifiers,
            )
        )


def build_telegram_router(
    services: WebServices,
    manager: TelegramSettingsManagerProtocol,
) -> APIRouter:
    router = APIRouter(prefix="/api/sources/telegram")
    read_deps = [Depends(read_guard(services.token))]
    write_deps = [Depends(post_guard(services.token))]

    @router.get(
        "/state",
        description="Return current Telegram fallback connection status and masked settings.",
        dependencies=read_deps,
    )
    async def telegram_state() -> Response:
        snapshot = manager.get_state()
        return JSONResponse(snapshot.model_dump(mode="json"), status_code=200)

    _register_auth_routes(router, manager, write_deps)
    _register_config_routes(router, manager, write_deps)
    return router
