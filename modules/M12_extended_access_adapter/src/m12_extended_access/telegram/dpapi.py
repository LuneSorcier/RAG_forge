import base64
import binascii
import ctypes
import os
import re
import shutil
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

from m12_extended_access.telegram.models import TelegramSourceError

CRYPTPROTECT_UI_FORBIDDEN: int = 0x1
TOKEN_QUERY: int = 0x0008
TOKEN_USER_CLASS: int = 1
DPAPI_PREFIX: str = "dpapi:"
ICACLS_TIMEOUT_SECONDS: float = 15.0
MIN_PRINTABLE_ASCII: int = 32
DEL_ASCII: int = 127
SID_PATTERN: re.Pattern[str] = re.compile(r"^S-1-[0-9-]+$")


def _require_windows() -> None:
    if sys.platform != "win32":
        msg = "Windows DPAPI and ACL helpers are supported only on Windows"
        raise TelegramSourceError(msg)


def _local_free(ptr: object) -> None:
    if sys.platform != "win32" or not ptr:
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    kernel32.LocalFree(ptr)


def _invoke_crypt32(
    blob_type: type[ctypes.Structure],
    in_blob: ctypes.Structure,
    out_blob: ctypes.Structure,
    *,
    protect: bool,
) -> None:
    if sys.platform != "win32":
        raise TelegramSourceError
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    func = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    second = wintypes.LPCWSTR if protect else ctypes.POINTER(wintypes.LPWSTR)
    blob_ptr = ctypes.POINTER(blob_type)
    func.argtypes = [
        blob_ptr,
        second,
        blob_ptr,
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        blob_ptr,
    ]
    func.restype = wintypes.BOOL
    ok = func(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        action = "CryptProtectData" if protect else "CryptUnprotectData"
        msg = f"DPAPI {action} failed with Win32 error {ctypes.get_last_error()}"
        raise TelegramSourceError(msg)


def _run_dpapi(raw: bytes, *, protect: bool) -> bytes:
    _require_windows()
    if not protect and not raw:
        msg = "DPAPI ciphertext must not be empty"
        raise TelegramSourceError(msg)

    class DataBlob(ctypes.Structure):
        _fields_ = (("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char)))

    in_buf = ctypes.create_string_buffer(raw, max(len(raw), 1))
    in_blob = DataBlob(len(raw), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = DataBlob()
    _invoke_crypt32(DataBlob, in_blob, out_blob, protect=protect)
    try:
        if not out_blob.pbData or out_blob.cbData == 0:
            return b""
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if not protect and out_blob.pbData and out_blob.cbData > 0:
            ctypes.memset(out_blob.pbData, 0, out_blob.cbData)
        _local_free(out_blob.pbData)


def dpapi_encrypt_bytes(plaintext: bytes) -> bytes:
    return _run_dpapi(plaintext, protect=True)


def dpapi_decrypt_bytes(ciphertext: bytes) -> bytes:
    return _run_dpapi(ciphertext, protect=False)


def protect_secret(plaintext: str) -> str:
    ciphertext = dpapi_encrypt_bytes(plaintext.encode("utf-8"))
    encoded = base64.b64encode(ciphertext).decode("ascii")
    return f"{DPAPI_PREFIX}{encoded}"


def unprotect_secret(encoded: str) -> str:
    if not encoded.startswith(DPAPI_PREFIX):
        msg = "Encrypted secret must begin with dpapi: prefix"
        raise TelegramSourceError(msg)
    payload = encoded[len(DPAPI_PREFIX) :]
    if not payload:
        msg = "Encrypted secret payload is empty"
        raise TelegramSourceError(msg)
    try:
        ciphertext = base64.b64decode(payload.encode("ascii"), validate=True)
    except (ValueError, binascii.Error) as exc:
        msg = "Encrypted secret contains invalid base64 data"
        raise TelegramSourceError(msg) from exc
    raw = dpapi_decrypt_bytes(ciphertext)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        msg = "Decrypted secret is not valid UTF-8"
        raise TelegramSourceError(msg) from exc


def _sid_pointer_to_string(sid_ptr: int) -> str:
    if sys.platform != "win32":
        raise TelegramSourceError
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    sid_str = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(sid_ptr, ctypes.byref(sid_str)):
        msg = f"ConvertSidToStringSidW failed with Win32 error {ctypes.get_last_error()}"
        raise TelegramSourceError(msg)
    try:
        value = sid_str.value or ""
    finally:
        kernel32.LocalFree(sid_str)
    if SID_PATTERN.fullmatch(value) is None:
        msg = "Current Windows user SID has unexpected format"
        raise TelegramSourceError(msg)
    return value


def _extract_sid_pointer(buffer: ctypes.Array[ctypes.c_char]) -> int:
    class SidAndAttributes(ctypes.Structure):
        _fields_ = (
            ("Sid", ctypes.c_void_p),
            ("Attributes", wintypes.DWORD),
        )

    class TokenUser(ctypes.Structure):
        _fields_ = (("User", SidAndAttributes),)

    user = ctypes.cast(buffer, ctypes.POINTER(TokenUser)).contents
    sid_ptr = user.User.Sid
    if not sid_ptr:
        msg = "Windows token returned an empty user SID"
        raise TelegramSourceError(msg)
    return int(sid_ptr)


def _read_token_user_sid(token_handle: wintypes.HANDLE) -> str:
    if sys.platform != "win32":
        raise TelegramSourceError
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    needed = wintypes.DWORD(0)
    advapi32.GetTokenInformation(token_handle, TOKEN_USER_CLASS, None, 0, ctypes.byref(needed))
    if needed.value == 0:
        msg = f"GetTokenInformation sizing failed with Win32 error {ctypes.get_last_error()}"
        raise TelegramSourceError(msg)
    buffer = ctypes.create_string_buffer(needed.value)
    if not advapi32.GetTokenInformation(
        token_handle, TOKEN_USER_CLASS, buffer, needed.value, ctypes.byref(needed)
    ):
        msg = f"GetTokenInformation failed with Win32 error {ctypes.get_last_error()}"
        raise TelegramSourceError(msg)
    return _sid_pointer_to_string(_extract_sid_pointer(buffer))


def current_user_sid() -> str:
    _require_windows()
    if sys.platform != "win32":
        raise TelegramSourceError
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        msg = f"OpenProcessToken failed with Win32 error {ctypes.get_last_error()}"
        raise TelegramSourceError(msg)
    try:
        return _read_token_user_sid(token)
    finally:
        kernel32.CloseHandle(token)


def _resolve_icacls_executable() -> Path:
    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    candidate = Path(system_root) / "System32" / "icacls.exe"
    if candidate.is_file():
        return candidate
    found = shutil.which("icacls")
    if found is None:
        msg = "icacls.exe was not found on this Windows system"
        raise TelegramSourceError(msg)
    return Path(found)


def _validate_acl_target(path: Path) -> Path:
    resolved = path.resolve()
    text = str(resolved)
    if not resolved.exists():
        msg = f"Cannot apply ACL to missing path: {resolved.name}"
        raise TelegramSourceError(msg)
    if text.startswith(("/", "-")) or any(
        ord(ch) < MIN_PRINTABLE_ASCII or ord(ch) == DEL_ASCII for ch in text
    ):
        msg = "Target path contains unsafe characters for icacls"
        raise TelegramSourceError(msg)
    return resolved


def restrict_path_to_current_user(path: Path) -> None:
    _require_windows()
    resolved = _validate_acl_target(path)
    sid = current_user_sid()
    icacls_exe = _resolve_icacls_executable()
    perm = "(OI)(CI)F" if resolved.is_dir() else "F"
    grant_arg = f"*{sid}:{perm}"
    command = [str(icacls_exe), str(resolved), "/inheritance:r", "/grant:r", grant_arg]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ICACLS_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        msg = f"Failed to execute icacls for {resolved.name}"
        raise TelegramSourceError(msg) from exc
    if completed.returncode != 0:
        msg = f"icacls failed with exit code {completed.returncode}"
        raise TelegramSourceError(msg)
