"""P2-16: the curated market registry - metadata, licences and publisher signatures.

The registry is a signed JSON catalogue. Every entry carries the digest of the exact archive
it points at, and the catalogue as a whole carries an HMAC over its entries, keyed by a
publisher key the harness holds locally. Nothing is fetched automatically: the catalogue
ships with the build, and a remote catalogue would need the outbound transport that P2-12
deliberately left disabled.

What this buys, concretely:

* an entry cannot be edited to point at a different archive without the signature failing;
* an install can only use the archive whose digest matches the signed entry;
* the licence and publisher are always displayed next to the install button, because a
  marketplace that hides them is how operators end up shipping copyleft code.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CATALOG_NAME = "catalog.json"
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024


class MarketError(RuntimeError):
    """A catalogue or entry that cannot be trusted."""


@dataclass(frozen=True)
class RegistryEntry:
    id: str
    name: str
    version: str
    publisher: str
    licence: str
    digest: str
    archive: str
    description: str = ""
    category: str = "research"
    homepage: str = ""
    permissions: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "RegistryEntry":
        required = ("id", "name", "version", "publisher", "licence", "digest", "archive")
        for key in required:
            if not str(payload.get(key) or "").strip():
                raise MarketError(f"registry entry is missing {key}")
        digest = str(payload["digest"]).lower()
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise MarketError("registry entries must carry a 64 character sha256 digest")
        archive = str(payload["archive"])
        if archive.startswith(("/", "\\")) or ".." in archive.replace("\\", "/").split("/"):
            raise MarketError("the archive path must stay inside the catalogue directory")
        return cls(
            id=str(payload["id"]),
            name=str(payload["name"]),
            version=str(payload["version"]),
            publisher=str(payload["publisher"]),
            licence=str(payload["licence"]),
            digest=digest,
            archive=archive,
            description=str(payload.get("description") or ""),
            category=str(payload.get("category") or "research"),
            homepage=str(payload.get("homepage") or ""),
            permissions=[str(item) for item in payload.get("permissions") or []],
        )

    def describe(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Catalog:
    entries: list[RegistryEntry]
    signature: str
    source: str = CATALOG_NAME

    def find(self, entry_id: str) -> RegistryEntry:
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        raise MarketError(f"unknown catalogue entry: {entry_id}")

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "signed": bool(self.signature),
            "entries": [entry.describe() for entry in self.entries],
        }


def catalog_payload(entries: list[RegistryEntry]) -> bytes:
    """The exact bytes that get signed: entries in catalogue order, sorted keys."""

    return json.dumps([entry.describe() for entry in entries], ensure_ascii=False, sort_keys=True).encode("utf-8")


def sign_catalog(entries: list[RegistryEntry], key: str) -> str:
    return hmac.new(key.encode("utf-8"), catalog_payload(entries), hashlib.sha256).hexdigest()


def verify_catalog(entries: list[RegistryEntry], signature: str, key: str) -> bool:
    if not signature or not key:
        return False
    expected = sign_catalog(entries, key)
    return hmac.compare_digest(expected, signature.lower())


def load_catalog(path: Path, key: str | None, *, require_signature: bool = True) -> Catalog:
    path = Path(path)
    if not path.is_file():
        raise MarketError(f"no catalogue at {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise MarketError(f"the catalogue is not valid json: {error}") from error
    if not isinstance(payload, dict):
        raise MarketError("the catalogue must be a json object")
    entries = [RegistryEntry.from_dict(item) for item in payload.get("entries") or []]
    if not entries:
        raise MarketError("the catalogue is empty")
    signature = str(payload.get("signature") or "")
    catalog = Catalog(entries=entries, signature=signature, source=path.name)
    if require_signature:
        if not key:
            raise MarketError("this catalogue requires a publisher key before it can be shown")
        if not verify_catalog(entries, signature, key):
            raise MarketError("the catalogue signature does not match its contents")
    return catalog


def archive_path(catalog: Catalog, entry: RegistryEntry, catalog_path: Path) -> Path:
    base = Path(catalog_path).resolve().parent
    candidate = (base / entry.archive).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as error:
        raise MarketError("the archive path escapes the catalogue directory") from error
    if not candidate.is_file():
        raise MarketError(f"the catalogue points at a missing archive: {entry.archive}")
    size = candidate.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        raise MarketError("the archive is larger than the 32 MiB limit")
    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    if not hmac.compare_digest(digest, entry.digest):
        raise MarketError("the archive digest does not match the signed catalogue entry")
    return candidate


__all__ = [
    "CATALOG_NAME",
    "Catalog",
    "MarketError",
    "RegistryEntry",
    "archive_path",
    "catalog_payload",
    "load_catalog",
    "sign_catalog",
    "verify_catalog",
]
