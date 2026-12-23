import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from m12_extended_access.contracts import TelegramProbeOutcome

POLL_SLICE_SECONDS: float = 0.5
DIALOG_LIMIT: int = 200
PROBE_MESSAGE_LIMIT: int = 10
CHANNEL_ID_OFFSET: int = 1_000_000_000_000


class AuthInnerClient(Protocol):
    async def connect(self) -> None: ...
    def disconnect(self) -> object: ...
    async def is_user_authorized(self) -> bool: ...
    async def send_code_request(self, phone: str) -> object: ...
    async def sign_in(
        self,
        phone: str | None = None,
        code: str | int | None = None,
        *,
        password: str | None = None,
        phone_code_hash: str | None = None,
    ) -> object: ...
    async def get_entity(self, entity: object) -> object: ...
    async def get_dialogs(self, limit: int | None = None) -> Sequence[object]: ...
    async def send_message(self, entity: object, message: str = "") -> object: ...
    async def get_messages(
        self,
        entity: object,
        limit: int | None = None,
        *,
        min_id: int = 0,
        reverse: bool = False,
    ) -> object: ...


def silent_auth_logger() -> logging.Logger:
    logger = logging.getLogger("m12.telethon.auth")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    logger.propagate = False
    return logger


def flood_seconds(exc: BaseException) -> int:
    raw = getattr(exc, "seconds", 0)
    return max(1, int(raw)) if isinstance(raw, (int, float)) else 1


def entity_display_name(entity: object, fallback: str) -> str:
    title = getattr(entity, "title", None)
    if isinstance(title, str) and title.strip():
        return title.strip()
    first = getattr(entity, "first_name", None)
    last = getattr(entity, "last_name", None)
    parts = [part.strip() for part in (first, last) if isinstance(part, str) and part.strip()]
    if parts:
        return " ".join(parts)
    username = getattr(entity, "username", None)
    if isinstance(username, str) and username.strip():
        return f"@{username.strip()}"
    return fallback


def is_group_entity(entity: object) -> bool:
    cls_name = type(entity).__name__
    return cls_name in {"Chat", "Channel"} or bool(getattr(entity, "megagroup", False))


def _dialog_matches_id(dialog: object, ent: object, wanted_id: int) -> bool:
    dialog_id = getattr(dialog, "id", None)
    if isinstance(dialog_id, int) and dialog_id == wanted_id:
        return True
    ent_id = getattr(ent, "id", None)
    if not isinstance(ent_id, int):
        return False
    if ent_id == wanted_id:
        return True
    return (
        ent_id > 0 and is_group_entity(ent) and wanted_id in {-ent_id, -CHANNEL_ID_OFFSET - ent_id}
    )


def _match_dialog(dialogs: Sequence[object], handle: str, *, is_num: bool) -> object | None:
    wanted_id = int(handle) if is_num else None
    for dialog in dialogs:
        ent = getattr(dialog, "entity", dialog)
        if wanted_id is not None and _dialog_matches_id(dialog, ent, wanted_id):
            return ent
        uname = getattr(ent, "username", None)
        if isinstance(uname, str) and uname.lower() == handle.lower():
            return ent
    return None


async def resolve_auth_entity(client: AuthInnerClient, handle: str, kind: str) -> object | None:
    is_num = kind == "group" and handle.startswith("-") and handle[1:].isdigit()
    ref: str | int = int(handle) if is_num else handle
    found: object | None = None
    try:
        found = await client.get_entity(ref)
    except (ValueError, KeyError):
        dialogs = await client.get_dialogs(limit=DIALOG_LIMIT)
        found = _match_dialog(dialogs, handle, is_num=is_num)
        if found is None:
            try:
                found = await client.get_entity(ref)
            except (ValueError, KeyError):
                found = None
    return found


async def wait_bot_probe_reply(
    client: AuthInnerClient, entity: object, sent_id: int, timeout_seconds: float
) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    cursor_id = sent_id
    while True:
        raw_msgs = await client.get_messages(
            entity, limit=PROBE_MESSAGE_LIMIT, min_id=cursor_id, reverse=True
        )
        if isinstance(raw_msgs, Sequence):
            for item in raw_msgs:
                item_id = getattr(item, "id", 0)
                if isinstance(item_id, int):
                    cursor_id = max(cursor_id, item_id)
                if not bool(getattr(item, "out", False)):
                    return True
        remaining = deadline - loop.time()
        if remaining <= 0.0:
            return False
        await asyncio.sleep(min(POLL_SLICE_SECONDS, remaining))


def _non_bot_outcome(kind: str, entity: object, display_name: str) -> TelegramProbeOutcome | None:
    is_group = is_group_entity(entity)
    is_bot = bool(getattr(entity, "bot", False)) and not is_group
    if kind == "bot" and not is_bot:
        return TelegramProbeOutcome(
            ok=False, status="handle is not a bot", display_name=display_name
        )
    if kind == "group":
        if is_bot:
            return TelegramProbeOutcome(
                ok=False, status="handle is not a group", display_name=display_name
            )
        return TelegramProbeOutcome(ok=True, status="ok", display_name=display_name)
    return None


async def _probe_bot_entity(
    client: AuthInnerClient,
    entity: object,
    display_name: str,
    timeout_seconds: float,
) -> TelegramProbeOutcome:
    sent = await client.send_message(entity, "/start")
    sent_id_raw = getattr(sent, "id", 0)
    sent_id = int(sent_id_raw) if isinstance(sent_id_raw, int) else 0
    answered = await wait_bot_probe_reply(client, entity, sent_id, timeout_seconds)
    status = "ok" if answered else "bot never answered"
    return TelegramProbeOutcome(ok=answered, status=status, display_name=display_name)


async def run_target_probe(
    client: AuthInnerClient,
    handle: str,
    kind: str,
    timeout_seconds: float,
) -> TelegramProbeOutcome:
    if not await client.is_user_authorized():
        return TelegramProbeOutcome(ok=False, status="session invalid")
    entity = await resolve_auth_entity(client, handle, kind)
    if entity is None:
        return TelegramProbeOutcome(ok=False, status="handle not found")
    display_name = entity_display_name(entity, handle)
    direct = _non_bot_outcome(kind, entity, display_name)
    if direct is not None:
        return direct
    return await _probe_bot_entity(client, entity, display_name, timeout_seconds)
