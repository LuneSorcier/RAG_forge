import binascii
import inspect
import struct

from telethon import TelegramClient
from telethon.errors import (
    ApiIdInvalidError,
    AuthKeyError,
    ChannelPrivateError,
    ChatWriteForbiddenError,
    FloodError,
    FloodPremiumWaitError,
    FloodWaitError,
    InvalidBufferError,
    InvalidChecksumError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    RPCError,
    SecurityError,
    SessionPasswordNeededError,
    SlowModeWaitError,
    UnauthorizedError,
    UserIsBlockedError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.sessions import StringSession

from m12_extended_access.contracts import (
    TelegramApiError,
    TelegramAuthClientProtocol,
    TelegramProbeOutcome,
)
from m12_extended_access.telegram.auth_probe import (
    AuthInnerClient,
    flood_seconds,
    run_target_probe,
    silent_auth_logger,
)


def _flood_errors() -> tuple[type[BaseException], ...]:
    return (FloodError, FloodWaitError, SlowModeWaitError, FloodPremiumWaitError)


def _auth_transport_errors() -> tuple[type[BaseException], ...]:
    return (
        RPCError,
        SecurityError,
        InvalidBufferError,
        InvalidChecksumError,
        AuthKeyError,
        OSError,
        TimeoutError,
    )


def _auth_check_errors() -> tuple[type[BaseException], ...]:
    return (UnauthorizedError, *_auth_transport_errors())


def _handle_missing_errors() -> tuple[type[BaseException], ...]:
    return (
        UsernameNotOccupiedError,
        UsernameInvalidError,
        ChannelPrivateError,
        ChatWriteForbiddenError,
        UserIsBlockedError,
    )


def _api_id_rejected_error() -> TelegramApiError:
    return TelegramApiError(
        422,
        "api_id/api_hash rejected",
        field_errors=(("api_id", "api_id/api_hash rejected"),),
    )


def _flood_api_error(exc: BaseException) -> TelegramApiError:
    sec = flood_seconds(exc)
    return TelegramApiError(
        429, f"flood-waited, retry in {sec}s", extra=(("retry_after_seconds", sec),)
    )


class TelethonAuthClient(TelegramAuthClientProtocol):
    def __init__(
        self,
        api_id: int,
        api_hash: str,
        session_string: str | None = None,
        *,
        inner_client: AuthInnerClient | None = None,
    ) -> None:
        try:
            self._session = StringSession(session_string)
        except (ValueError, struct.error, binascii.Error) as exc:
            msg = "session invalid"
            raise TelegramApiError(400, msg) from exc
        self._client: AuthInnerClient = (
            inner_client
            if inner_client is not None
            else TelegramClient(
                self._session,
                api_id,
                api_hash,
                flood_sleep_threshold=0,
                receive_updates=False,
                base_logger=silent_auth_logger(),
            )
        )

    async def connect(self) -> None:
        try:
            await self._client.connect()
        except ApiIdInvalidError as exc:
            raise _api_id_rejected_error() from exc
        except _auth_transport_errors() as exc:
            msg = f"Unable to connect to Telegram: {type(exc).__name__}"
            raise TelegramApiError(502, msg) from exc

    async def disconnect(self) -> None:
        try:
            outcome = self._client.disconnect()
            if inspect.isawaitable(outcome):
                await outcome
        except _auth_transport_errors():
            return

    async def is_user_authorized(self) -> bool:
        try:
            return await self._client.is_user_authorized()
        except _auth_check_errors():
            return False

    async def send_code_request(self, phone: str) -> str:
        try:
            sent = await self._client.send_code_request(phone)
        except ApiIdInvalidError as exc:
            raise _api_id_rejected_error() from exc
        except PhoneNumberInvalidError as exc:
            raise TelegramApiError(
                422,
                "Invalid phone number",
                field_errors=(("phone", "Telegram rejected this phone number"),),
            ) from exc
        except _flood_errors() as exc:
            raise _flood_api_error(exc) from exc
        except _auth_transport_errors() as exc:
            msg = f"Failed to request login code: {type(exc).__name__}"
            raise TelegramApiError(502, msg) from exc
        code_hash = getattr(sent, "phone_code_hash", "")
        if not isinstance(code_hash, str) or not code_hash:
            msg = "Telegram returned an empty phone_code_hash"
            raise TelegramApiError(502, msg)
        return code_hash

    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str:
        try:
            await self._client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
        except SessionPasswordNeededError:
            return "2fa_required"
        except PhoneCodeInvalidError:
            return "invalid_code"
        except PhoneCodeExpiredError:
            return "expired_code"
        except _flood_errors() as exc:
            raise _flood_api_error(exc) from exc
        except _auth_transport_errors() as exc:
            msg = f"Telegram sign-in failed: {type(exc).__name__}"
            raise TelegramApiError(502, msg) from exc
        return "ok"

    async def sign_in_password(self, password: str) -> str:
        try:
            await self._client.sign_in(password=password)
        except PasswordHashInvalidError:
            return "invalid_password"
        except _flood_errors() as exc:
            raise _flood_api_error(exc) from exc
        except _auth_transport_errors() as exc:
            msg = f"Telegram 2FA verification failed: {type(exc).__name__}"
            raise TelegramApiError(502, msg) from exc
        return "ok"

    def export_session(self) -> str:
        return self._session.save()

    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome:
        outcome: TelegramProbeOutcome
        try:
            outcome = await run_target_probe(self._client, handle, kind, timeout_seconds)
        except ApiIdInvalidError:
            outcome = TelegramProbeOutcome(ok=False, status="api_id/api_hash rejected")
        except (UnauthorizedError, AuthKeyError):
            outcome = TelegramProbeOutcome(ok=False, status="session invalid")
        except _handle_missing_errors():
            outcome = TelegramProbeOutcome(ok=False, status="handle not found")
        except _flood_errors() as exc:
            outcome = TelegramProbeOutcome(
                ok=False, status=f"flood-waited, retry in {flood_seconds(exc)}s"
            )
        except _auth_transport_errors():
            outcome = TelegramProbeOutcome(ok=False, status="bot never answered")
        return outcome


def create_telethon_auth_client(
    api_id: int, api_hash: str, session_string: str | None = None
) -> TelegramAuthClientProtocol:
    return TelethonAuthClient(api_id, api_hash, session_string)
