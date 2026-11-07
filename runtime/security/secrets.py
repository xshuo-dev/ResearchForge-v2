"""Windows credential protection for MCP server secrets (P2-14).

MCP servers frequently need a token to reach a documented service. Storing those tokens
in plain text in the SQLite file would put them in every backup of the harness state, so
they are encrypted with DPAPI (``CryptProtectData``): the ciphertext is bound to this
Windows account on this machine, and decryption by another user fails at the OS boundary
rather than in our code.

Redaction lives here too, because the same secrets must never reach a log line, an event
payload or an error message.
"""

from __future__ import annotations

import base64
import ctypes
import json
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Iterable

REDACTED = "***redacted***"
MIN_SECRET_LENGTH = 8


class SecretError(RuntimeError):
    """A secret could not be protected, restored or registered for redaction."""


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DataBlob:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def protect(secret: str) -> str:
    """Encrypt to a base64 blob that only this Windows account can decrypt."""

    if not secret:
        raise SecretError("refusing to protect an empty secret")
    buffer_in = _blob(secret.encode("utf-8"))
    buffer_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptProtectData(  # type: ignore[attr-defined]
        ctypes.byref(buffer_in),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(buffer_out),
    )
    if not ok:
        raise SecretError(f"CryptProtectData failed: {ctypes.GetLastError()}")
    try:
        raw = ctypes.string_at(buffer_out.pbData, buffer_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(buffer_out.pbData)  # type: ignore[attr-defined]
    return base64.b64encode(raw).decode("ascii")


def unprotect(blob: str) -> str:
    """Decrypt a blob produced by :func:`protect` for the current account."""

    if not blob:
        raise SecretError("refusing to decrypt an empty blob")
    try:
        raw = base64.b64decode(blob.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError) as error:
        raise SecretError("the stored secret is not valid base64") from error
    buffer_in = _blob(raw)
    buffer_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(  # type: ignore[attr-defined]
        ctypes.byref(buffer_in),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(buffer_out),
    )
    if not ok:
        raise SecretError(
            "CryptUnprotectData failed - the secret was protected by another account or machine"
        )
    try:
        return ctypes.string_at(buffer_out.pbData, buffer_out.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(buffer_out.pbData)  # type: ignore[attr-defined]


@dataclass
class SecretStore:
    """Encrypted secrets keyed by ``<server>/<name>``, plus values to redact."""

    store: object
    prefix: str = "secret."
    _values: list[str] = field(default_factory=list, repr=False)

    def _key(self, server_id: str, name: str) -> str:
        return f"{self.prefix}{server_id}.{name}"

    def put(self, server_id: str, name: str, value: str) -> None:
        if len(value) < MIN_SECRET_LENGTH:
            raise SecretError(f"{name} is shorter than {MIN_SECRET_LENGTH} characters")
        self.store.set_setting(self._key(server_id, name), protect(value))  # type: ignore[attr-defined]
        self._values.append(value)
        self.store.audit("secret_stored", {"server": server_id, "name": name})  # type: ignore[attr-defined]

    def get(self, server_id: str, name: str) -> str | None:
        blob = self.store.get_setting(self._key(server_id, name))  # type: ignore[attr-defined]
        if not blob:
            return None
        value = unprotect(blob)
        if value not in self._values:
            self._values.append(value)
        return value

    def forget(self, server_id: str, name: str) -> bool:
        existed = bool(self.store.get_setting(self._key(server_id, name)))  # type: ignore[attr-defined]
        self.store.set_setting(self._key(server_id, name), "")  # type: ignore[attr-defined]
        if existed:
            self.store.audit("secret_forgotten", {"server": server_id, "name": name})  # type: ignore[attr-defined]
        return existed

    def names(self, server_id: str) -> list[str]:
        found: list[str] = []
        prefix = f"{self.prefix}{server_id}."
        for row in self.store.list_settings():  # type: ignore[attr-defined]
            if row["key"].startswith(prefix):
                found.append(row["key"][len(prefix) :])
        return sorted(found)

    # ------------------------------------------------------------ redaction

    def register(self, *values: str) -> None:
        for value in values:
            if value and value not in self._values:
                self._values.append(value)

    def redact(self, text: str) -> str:
        if not text:
            return text
        result = text
        for value in sorted(self._values, key=len, reverse=True):
            if len(value) < MIN_SECRET_LENGTH:
                continue
            result = result.replace(value, REDACTED)
        return result

    def redact_mapping(self, mapping: dict[str, object]) -> dict[str, object]:
        return {key: self.redact(str(value)) for key, value in mapping.items()}


def redact_environment(env: dict[str, str], secrets: Iterable[str] = ()) -> dict[str, str]:
    """Environment variables whose *names* look sensitive are masked before logging."""

    markers = ("key", "token", "secret", "password", "credential", "auth")
    masked: dict[str, str] = {}
    for name, value in env.items():
        lowered = name.lower()
        if any(marker in lowered for marker in markers) or value in secrets:
            masked[name] = REDACTED
        else:
            masked[name] = value
    return masked


def describe_blob(blob: str) -> dict[str, object]:
    """Safe metadata about a stored secret: never the plaintext."""

    try:
        raw = base64.b64decode(blob.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        return {"valid": False, "bytes": 0}
    return {"valid": True, "bytes": len(raw), "sha256_prefix": __import__("hashlib").sha256(raw).hexdigest()[:12]}


def dumps_redacted(payload: object, secrets: Iterable[str]) -> str:
    """``json.dumps`` then redact, so even nested payloads are safe to log."""

    text = json.dumps(payload, ensure_ascii=False, default=str)
    for value in sorted(set(secrets), key=len, reverse=True):
        if len(value) >= MIN_SECRET_LENGTH:
            text = text.replace(value, REDACTED)
    return text


__all__ = [
    "MIN_SECRET_LENGTH",
    "REDACTED",
    "SecretError",
    "SecretStore",
    "describe_blob",
    "dumps_redacted",
    "protect",
    "redact_environment",
    "unprotect",
]
