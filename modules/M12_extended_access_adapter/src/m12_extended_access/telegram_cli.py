import argparse
import asyncio
import getpass
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming, TelegramDocsAdapter
from m12_extended_access.contracts import (
    TelegramApiError,
    TelegramAuthClientFactory,
    TelegramSettingsManagerProtocol,
)
from m12_extended_access.telegram.cli_args import (
    build_cli_target,
    build_telegram_cli_parser,
    format_api_error,
)
from m12_extended_access.telegram.login_flow import verify_saved_session
from m12_extended_access.telegram.manager import create_telegram_manager
from m12_extended_access.telegram.manager_validation import redact_raw_secret
from m12_extended_access.telegram.models import TelegramSettings, TelegramSourceError
from m12_extended_access.telegram.protocol import TelegramClientFactory
from m12_extended_access.telegram.store import load_settings

__all__ = ("TelegramCliDeps", "build_cli_target", "main", "run_telegram_cli")

HTTP_UNPROCESSABLE: int = 422


@dataclass(frozen=True)
class TelegramCliDeps:
    input_fn: Callable[[str], str] | None = None
    getpass_fn: Callable[[str], str] | None = None
    stdout: TextIO | None = None
    stderr: TextIO | None = None
    auth_client_factory: TelegramAuthClientFactory | None = None
    docs_client_factory: TelegramClientFactory | None = None
    timing: TelegramAdapterTiming | None = None
    monotonic: Callable[[], float] | None = None


def _out(deps: TelegramCliDeps) -> TextIO:
    return deps.stdout if deps.stdout is not None else sys.stdout


def _err(deps: TelegramCliDeps) -> TextIO:
    return deps.stderr if deps.stderr is not None else sys.stderr


def _prompt(deps: TelegramCliDeps, label: str, *, secret: bool = False) -> str:
    if secret:
        fn = deps.getpass_fn if deps.getpass_fn is not None else getpass.getpass
        return fn(label)
    fn = deps.input_fn if deps.input_fn is not None else input
    return fn(label)


def _safe_load_stored(context: RuntimeContext) -> TelegramSettings:
    try:
        return load_settings(context.paths.repo_root, context=context)
    except TelegramSourceError:
        return TelegramSettings()


def _collect_login_targets(
    args: argparse.Namespace,
    stored: TelegramSettings,
    deps: TelegramCliDeps,
) -> list[dict[str, object]]:
    if args.handle:
        raw_items = [(str(args.handle).strip(), str(args.kind))]
        raw_items.extend((str(fb).strip(), "bot") for fb in args.fallback if str(fb).strip())
        return [{"handle": h, "kind": k, "enabled": True} for h, k in raw_items if h]
    if stored.targets:
        return [
            {"handle": item.handle, "kind": item.kind, "enabled": item.enabled}
            for item in stored.targets
        ]
    primary = _prompt(deps, "Primary bot or group handle: ").strip()
    extra_raw = _prompt(deps, "Fallback handles (comma-separated, optional): ").strip()
    entries: list[dict[str, object]] = []
    if primary:
        entries.append({"handle": primary, "kind": str(args.kind), "enabled": True})
    for part in extra_raw.split(","):
        cleaned = part.strip()
        if cleaned:
            entries.append({"handle": cleaned, "kind": "bot", "enabled": True})
    return entries


def _collect_login_creds(
    args: argparse.Namespace,
    stored: TelegramSettings,
    deps: TelegramCliDeps,
    context: RuntimeContext,
) -> tuple[object, str | None, str]:
    api_id: object = args.api_id or (
        stored.credentials.api_id if stored.credentials is not None else None
    )
    if api_id is None:
        api_id = _prompt(deps, "API ID (5-10 digits): ").strip()
    api_hash: str | None = None
    if stored.credentials is None:
        api_hash = _prompt(deps, "API hash (32 hex chars): ", secret=True).strip()
        redact_raw_secret(context, api_hash)
    phone: str = args.phone or (stored.credentials.phone if stored.credentials is not None else "")
    if not phone:
        phone = _prompt(deps, "Phone (E.164, e.g. +15551234567): ").strip()
    redact_raw_secret(context, phone, is_phone=True)
    return (api_id, api_hash, phone)


async def _run_verify_stage(
    manager: TelegramSettingsManagerProtocol,
    deps: TelegramCliDeps,
    context: RuntimeContext,
    *,
    is_twofa: bool,
) -> dict[str, object]:
    prompt_label = "2FA password: " if is_twofa else "Login code: "
    while True:
        entered = _prompt(deps, prompt_label, secret=is_twofa)
        redact_raw_secret(context, entered)
        try:
            if is_twofa:
                return await manager.verify(None, entered)
            return await manager.verify(entered.strip(), None)
        except TelegramApiError as error:
            print(format_api_error(error), file=_err(deps), flush=True)
            extra_map = dict(error.extra)
            if error.status_code != HTTP_UNPROCESSABLE or bool(extra_map.get("discarded", False)):
                raise


def _extract_saved_handles(saved: dict[str, object]) -> str:
    raw = saved.get("targets")
    if not isinstance(raw, list):
        return "none"
    names = [str(item["handle"]) for item in raw if isinstance(item, dict) and "handle" in item]
    return ", ".join(names) if names else "none"


async def _cmd_login(
    context: RuntimeContext, args: argparse.Namespace, deps: TelegramCliDeps
) -> int:
    stored = _safe_load_stored(context)
    api_id, api_hash, phone = _collect_login_creds(args, stored, deps, context)
    targets = _collect_login_targets(args, stored, deps)
    manager = create_telegram_manager(
        context, auth_client_factory=deps.auth_client_factory, monotonic=deps.monotonic
    )
    await manager.send_code(api_id, api_hash, phone)
    result = await _run_verify_stage(manager, deps, context, is_twofa=False)
    if result.get("status") == "2fa_required":
        result = await _run_verify_stage(manager, deps, context, is_twofa=True)
    enable_flag = (not bool(args.disabled)) and bool(targets)
    saved = await manager.save(
        enabled=enable_flag,
        targets=targets,
        supported_identifiers=stored.supported_identifiers,
    )
    print(f"Logged in as {saved.get('masked_phone') or 'Telegram account'}", file=_out(deps))
    print(f"Session: {saved.get('session_fingerprint')}", file=_out(deps))
    print(f"Targets: {_extract_saved_handles(saved)}", file=_out(deps))
    return 0


async def _cmd_whoami(context: RuntimeContext, deps: TelegramCliDeps) -> int:
    ok, snapshot, reason = await verify_saved_session(
        context, auth_client_factory=deps.auth_client_factory
    )
    if not ok:
        print(f"Status: {snapshot.status} ({reason})", file=_err(deps))
        return 1
    targets = ", ".join(f"{item.handle} ({item.kind})" for item in snapshot.targets)
    print(f"Status: {snapshot.status}", file=_out(deps))
    print(f"Phone: {snapshot.masked_phone or 'unknown'}", file=_out(deps))
    print(f"Session: {snapshot.session_fingerprint or 'none'}", file=_out(deps))
    print(f"Targets: {targets or 'none'}", file=_out(deps))
    print(f"Enabled: {str(snapshot.enabled).lower()}", file=_out(deps))
    return 0


async def _cmd_test(
    context: RuntimeContext, args: argparse.Namespace, deps: TelegramCliDeps
) -> int:
    manager = create_telegram_manager(
        context, auth_client_factory=deps.auth_client_factory, monotonic=deps.monotonic
    )
    override: list[dict[str, object]] | None = None
    if args.handle:
        override = [{"handle": str(args.handle), "kind": str(args.kind), "enabled": True}]
    result = await manager.test_connection(override)
    if result.display_name:
        print(f"Display name: {result.display_name}", file=_out(deps))
    print(f"Status: {result.status}", file=_out(deps))
    print(f"Latency: {result.latency_ms} ms", file=_out(deps))
    return 0 if result.ok else 1


def _cmd_send(context: RuntimeContext, query: str, deps: TelegramCliDeps) -> int:
    target = build_cli_target(query)
    adapter = TelegramDocsAdapter(
        context, client_factory=deps.docs_client_factory, timing=deps.timing
    )
    try:
        result = adapter.find(target)
    finally:
        adapter.close()
    if result.status == "local_file" and result.local_file is not None:
        spec = result.local_file
        print(f"Path: {spec.path}", file=_out(deps))
        print(f"Size: {spec.size_bytes}", file=_out(deps))
        print(f"SHA256: {spec.sha256}", file=_out(deps))
        print(f"Source: {spec.source_uri}", file=_out(deps))
        return 0
    print(f"{result.status}: {result.detail}", file=_err(deps))
    return 1


def _dispatch_command(
    context: RuntimeContext, parsed: argparse.Namespace, deps: TelegramCliDeps
) -> int:
    if parsed.command == "login":
        return asyncio.run(_cmd_login(context, parsed, deps))
    if parsed.command == "whoami":
        return asyncio.run(_cmd_whoami(context, deps))
    if parsed.command == "test":
        return asyncio.run(_cmd_test(context, parsed, deps))
    return _cmd_send(context, str(parsed.query), deps)


def run_telegram_cli(
    argv: Sequence[str] | None = None,
    *,
    deps: TelegramCliDeps | None = None,
) -> int:
    effective = deps or TelegramCliDeps()
    parsed = build_telegram_cli_parser().parse_args(argv)
    app_root = parsed.root if parsed.root is not None else Path.cwd()
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    exit_code = 1
    try:
        with open_runtime(request) as context:
            exit_code = _dispatch_command(context, parsed, effective)
    except TelegramApiError as error:
        print(format_api_error(error), file=_err(effective))
    except (TelegramSourceError, ValueError, OSError) as error:
        print(str(error), file=_err(effective))
    except (EOFError, KeyboardInterrupt):
        print("Cancelled", file=_err(effective))
    return exit_code


def main(argv: list[str] | None = None) -> int:
    return run_telegram_cli(argv)
