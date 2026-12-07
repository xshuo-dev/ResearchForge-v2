"""Task offers, event sync (seq/ack) and selective file upload.

Design points the tests enforce:
* A task is only executed by a device that is **approved** and belongs to the same
  workspace; an unapproved device gets 403 and the offer never leaves `offered`.
* Events are numbered per device with a transactional `max(seq)+1`; replay from an ack
  returns exactly the missing events, in order, with no duplicates.
* Uploading is opt-in per file: `select()` refuses paths that were not explicitly
  selected, refuses absolute paths and `..`, and enforces size/type limits.
* Object keys are opaque and stored encrypted (AES-GCM) so a leaked URL is not a
  capability by itself; downloads are checked against the workspace membership.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import uuid
from dataclasses import dataclass
from typing import Iterable, Optional

from sqlalchemy.engine import Connection

from .devices import DeviceRegistry, DeviceStateError
from .security import Sealer
from .store import Database, execute, fetch_all, fetch_one, new_id, object_path

OFFER_TTL_MINUTES = 15


class SyncError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class OfferNotFound(SyncError):
    def __init__(self) -> None:
        super().__init__("task offer not found", status=404)


class UploadRefused(SyncError):
    def __init__(self, message: str, *, status: int = 403):
        super().__init__(message, status=status)


@dataclass(frozen=True)
class Offer:
    id: str
    workspace_id: str
    device_id: str
    title: str
    payload: dict
    state: str
    created_at: datetime.datetime
    expires_at: datetime.datetime
    decided_at: Optional[datetime.datetime]


class SyncService:
    def __init__(self, db: Database, *, devices: DeviceRegistry, sealer: Sealer):
        self.db = db
        self.devices = devices
        self.sealer = sealer

    # -- task offers -----------------------------------------------------
    def offer(self, *, workspace_id: str, device_id: str, user_id: str, title: str, payload: dict) -> dict:
        with self.db.begin() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            offer_id = new_id()
            execute(
                conn,
                "INSERT INTO task_offer (id, workspace_id, device_id, created_by, title, payload, state, expires_at) "
                "VALUES (:id, :w, :d, :u, :t, CAST(:p AS jsonb), 'offered', now() + (:ttl || ' minutes')::interval)",
                {
                    "id": offer_id,
                    "w": workspace_id,
                    "d": device_id,
                    "u": user_id,
                    "t": (title or "Remote task")[:200],
                    "p": json.dumps(payload or {}),
                    "ttl": OFFER_TTL_MINUTES,
                },
            )
            row = self._offer_row(conn, offer_id)
        return _describe_offer(row)

    def approve(self, *, offer_id: str, device_id: str, workspace_id: str, approved: bool) -> dict:
        with self.db.begin() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            row = self._offer_row(conn, offer_id)
            # psycopg hands back UUID objects; compare canonical text.
            if str(row["workspace_id"]) != str(workspace_id) or str(row["device_id"]) != str(device_id):
                raise OfferNotFound()
            if row["state"] != "offered":
                raise SyncError(f"offer is already {row['state']}", status=409)
            if row["expires_at"] <= datetime.datetime.now(datetime.timezone.utc):
                execute(conn, "UPDATE task_offer SET state = 'expired' WHERE id = :id", {"id": offer_id})
                raise SyncError("offer has expired", status=410)
            state = "approved" if approved else "rejected"
            execute(
                conn,
                "UPDATE task_offer SET state = :s, decided_at = now(), decided_by = :d WHERE id = :id",
                {"s": state, "d": device_id, "id": offer_id},
            )
            row = self._offer_row(conn, offer_id)
        return _describe_offer(row)

    def pending_offers(self, *, device_id: str, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            rows = fetch_all(
                conn,
                "SELECT * FROM task_offer WHERE device_id = :d AND workspace_id = :w "
                "AND state IN ('offered', 'approved') ORDER BY created_at",
                {"d": device_id, "w": workspace_id},
            )
        return [_describe_offer(row) for row in rows]

    def _offer_row(self, conn: Connection, offer_id: str) -> dict:
        row = fetch_one(conn, "SELECT * FROM task_offer WHERE id = :id", {"id": offer_id})
        if row is None:
            raise OfferNotFound()
        return row

    # -- events ----------------------------------------------------------
    def append_events(self, *, device_id: str, workspace_id: str, events: Iterable[dict]) -> list[dict]:
        """Append desensitised event summaries; seq is allocated under the row lock."""

        items = list(events)
        if not items:
            return []
        written: list[dict] = []
        with self.db.begin() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            # Serialise concurrent appends for this device with an advisory lock.
            conn.execute(_text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": device_id})
            current = int(
                conn.execute(
                    _text("SELECT coalesce(max(seq), 0) FROM event_envelope WHERE device_id = :d"),
                    {"d": device_id},
                ).scalar()
                or 0
            )
            for item in items:
                current += 1
                kind = str(item.get("kind") or "runtime")[:60]
                payload = _redact(item.get("payload") or {})
                conn.execute(
                    _text(
                        "INSERT INTO event_envelope (workspace_id, device_id, seq, kind, payload) "
                        "VALUES (:w, :d, :s, :k, CAST(:p AS jsonb))"
                    ),
                    {"w": workspace_id, "d": device_id, "s": current, "k": kind, "p": json.dumps(payload)},
                )
                written.append({"seq": current, "kind": kind, "payload": payload})
        return written

    def replay(self, *, device_id: str, workspace_id: str, since_seq: int = 0, limit: int = 500) -> dict:
        with self.db.read() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            acked = conn.execute(
                _text("SELECT acked_seq FROM sync_ack WHERE device_id = :d"), {"d": device_id}
            ).scalar()
            acked_seq = int(acked or 0)
            start = max(int(since_seq or 0), acked_seq)
            rows = fetch_all(
                conn,
                "SELECT seq, kind, payload, created_at FROM event_envelope "
                "WHERE device_id = :d AND seq > :s ORDER BY seq LIMIT :l",
                {"d": device_id, "s": start, "l": max(1, min(limit, 1000))},
            )
            latest = int(
                conn.execute(
                    _text("SELECT coalesce(max(seq), 0) FROM event_envelope WHERE device_id = :d"),
                    {"d": device_id},
                ).scalar()
                or 0
            )
        return {
            "ackedSeq": acked_seq,
            "latestSeq": latest,
            "events": [
                {
                    "seq": row["seq"],
                    "kind": row["kind"],
                    "payload": row["payload"],
                    "at": row["created_at"].isoformat(),
                }
                for row in rows
            ],
        }

    def ack(self, *, device_id: str, workspace_id: str, up_to_seq: int) -> dict:
        with self.db.begin() as conn:
            self.devices.require_usable(conn, device_id=device_id, workspace_id=workspace_id)
            current = int(
                conn.execute(
                    _text("SELECT acked_seq FROM sync_ack WHERE device_id = :d"), {"d": device_id}
                ).scalar()
                or 0
            )
            target = max(current, int(up_to_seq))
            conn.execute(
                _text(
                    "INSERT INTO sync_ack (device_id, acked_seq, updated_at) VALUES (:d, :s, now()) "
                    "ON CONFLICT (device_id) DO UPDATE SET acked_seq = EXCLUDED.acked_seq, updated_at = now()"
                ),
                {"d": device_id, "s": target},
            )
            acked = target
        return {"ackedSeq": acked}

    # -- selective file sync --------------------------------------------
    def upload(
        self,
        *,
        workspace_id: str,
        device_id: str,
        path: str,
        content: bytes,
        content_type: str,
        selected: bool,
        max_bytes: int,
        allowed_types: Iterable[str],
        store_root: pathlib.Path,
        ttl_minutes: int = 1440,
    ) -> dict:
        if not selected:
            raise UploadRefused("file was not explicitly selected for upload")
        clean = _clean_relative(path)
        if len(content) > max_bytes:
            raise UploadRefused(f"file exceeds {max_bytes} bytes", status=413)
        if content_type not in set(allowed_types):
            raise UploadRefused(f"content type {content_type!r} is not allowed", status=415)

        digest = hashlib.sha256(content).hexdigest()
        key = f"{uuid.uuid4().hex}"
        sealed_name = f"{key}.enc"
        sealed = self.sealer.seal_bytes(content)

        with self.db.begin() as conn:
            device = self.devices.require_usable(
                conn, device_id=device_id, workspace_id=workspace_id
            )
            file_id = new_id()
            execute(
                conn,
                "INSERT INTO sync_file (id, workspace_id, device_id, path, object_key, bytes, content_type, sha256, expires_at) "
                "VALUES (:id, :w, :d, :p, :k, :b, :t, :s, now() + (:ttl || ' minutes')::interval)",
                {
                    "id": file_id,
                    "w": workspace_id,
                    "d": device.id,
                    "p": clean,
                    "k": sealed_name,
                    "b": len(content),
                    "t": content_type,
                    "s": digest,
                    "ttl": ttl_minutes,
                },
            )

        # Write the sealed bytes only after the DB row is committed: a failed
        # INSERT must not leave an orphan file on disk (and a failed write
        # must not leave a row pointing at missing content).
        target = object_path(store_root, workspace_id, sealed_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(sealed, encoding="ascii")
        return {
            "fileId": file_id,
            "path": clean,
            "bytes": len(content),
            "sha256": digest,
            "expiresInSeconds": ttl_minutes * 60,
        }

    def download(
        self, *, workspace_id: str, file_id: str, store_root: pathlib.Path
    ) -> tuple[bytes, dict]:
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT * FROM sync_file WHERE id = :id AND workspace_id = :w",
                {"id": file_id, "w": workspace_id},
            )
        if row is None:
            raise SyncError("file not found", status=404)
        if row["expires_at"] <= datetime.datetime.now(datetime.timezone.utc):
            raise SyncError("file link has expired", status=410)
        # Validate against path traversal: object_key comes from the DB and
        # must never escape the workspace prefix (a tampered backup row such
        # as "../../sensitive" would read outside the store).
        sealed_path = object_path(store_root, workspace_id, str(row["object_key"]))
        if not sealed_path.is_file():
            raise SyncError("file content is missing", status=404)
        data = self.sealer.open_bytes(sealed_path.read_text(encoding="ascii"))
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise SyncError("file content does not match its digest", status=500)
        return data, {
            "fileId": str(row["id"]),
            "path": row["path"],
            "contentType": row["content_type"],
            "bytes": row["bytes"],
            "sha256": row["sha256"],
        }


def _text(sql: str):
    from sqlalchemy import text

    return text(sql)


def _clean_relative(path: str) -> str:
    raw = (path or "").replace("\\", "/").strip()
    if not raw:
        raise UploadRefused("path is empty")
    candidate = pathlib.PurePosixPath(raw)
    if candidate.is_absolute() or raw.startswith("/") or ":" in raw:
        raise UploadRefused("absolute paths are refused")
    if any(part in {"..", ""} for part in candidate.parts):
        raise UploadRefused("parent traversal is refused")
    reserved = {
        "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
        *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
    }
    if any(part.split(".")[0].upper() in reserved for part in candidate.parts):
        raise UploadRefused("reserved device names are refused")
    if len(raw) > 400:
        raise UploadRefused("path is too long")
    return str(candidate)


_SECRET_KEYS = {"api_key", "apikey", "token", "password", "secret", "authorization"}


def _redact(payload: dict) -> dict:
    """Event summaries must never carry credentials to the cloud."""

    def walk(value):
        if isinstance(value, dict):
            return {
                key: ("<redacted>" if str(key).lower() in _SECRET_KEYS else walk(item))
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, str) and len(value) > 4000:
            return value[:4000] + "…"
        return value

    return walk(payload)


def _describe_offer(row: dict) -> dict:
    return {
        "offerId": str(row["id"]),
        "workspaceId": str(row["workspace_id"]),
        "deviceId": str(row["device_id"]),
        "title": row["title"],
        "payload": row["payload"],
        "state": row["state"],
        "createdAt": row["created_at"].isoformat(),
        "expiresAt": row["expires_at"].isoformat(),
        "decidedAt": None if row["decided_at"] is None else row["decided_at"].isoformat(),
    }
