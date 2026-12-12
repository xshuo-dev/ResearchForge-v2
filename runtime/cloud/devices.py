"""Device pairing, approval and revocation.

Model: a desktop device generates an Ed25519 keypair locally and shows a short
pairing code; the web UI (already authenticated) enters the code, chooses the
workspace and **explicitly approves** the device. Until that approval the device can
do nothing; after revocation it keeps its identity but every sync/API call is refused.

Codes are 8 characters from an unambiguous alphabet, hashed at rest, single-use, and
destroyed after 5 wrong attempts.
"""

from __future__ import annotations
import logging
import sys

import datetime
import hashlib
import secrets
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.engine import Connection

from .security import fingerprint
from .store import Database, execute, fetch_all, fetch_one, new_id

CODE_ALPHABET = "ACDEFGHJKLMNPQRTUVWXY3456789"  # no 0/O, 1/I/L, 2/Z, S/5, B/8 confusions
CODE_LENGTH = 8
CODE_TTL_MINUTES = 10
MAX_CODE_ATTEMPTS = 5
PUBLIC_KEY_BYTES = 32



_log = logging.getLogger(__name__)
class DeviceError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class DeviceNotFound(DeviceError):
    def __init__(self, message: str = "device not found"):
        super().__init__(message, status=404)


class DeviceStateError(DeviceError):
    def __init__(self, message: str, *, status: int = 409):
        super().__init__(message, status=status)


def new_pairing_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def code_hash(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Device:
    id: str
    workspace_id: str
    owner_id: str
    name: str
    public_key: str
    fingerprint: str
    state: str
    created_at: datetime.datetime
    approved_at: Optional[datetime.datetime]
    revoked_at: Optional[datetime.datetime]

    @property
    def usable(self) -> bool:
        return self.state == "approved"


class DeviceRegistry:
    def __init__(self, db: Database):
        self.db = db

    # -- pairing ---------------------------------------------------------
    def start_pairing(
        self, *, user_id: str, workspace_id: str, device_name: str, public_key: str
    ) -> dict:
        self._check_key(public_key)
        name = (device_name or "").strip()[:80] or "Desktop"
        code = new_pairing_code()
        with self.db.begin() as conn:
            # A pending code for the same device name is replaced: only the newest is valid.
            execute(
                conn,
                "DELETE FROM pairing_code WHERE user_id = :u AND device_name = :n AND consumed_at IS NULL",
                {"u": user_id, "n": name},
            )
            execute(
                conn,
                "INSERT INTO pairing_code (code_hash, user_id, workspace_id, device_name, public_key, expires_at) "
                "VALUES (:h, :u, :w, :n, :k, now() + (:ttl || ' minutes')::interval)",
                {"h": code_hash(code), "u": user_id, "w": workspace_id, "n": name, "k": public_key, "ttl": CODE_TTL_MINUTES},
            )
        return {
            "code": code,
            "expiresInSeconds": CODE_TTL_MINUTES * 60,
            "deviceName": name,
        }

    def complete_pairing(self, *, code: str, approver_id: str, workspace_id: str) -> dict:
        """Called from the authenticated web session: approve the waiting device."""

        digest = code_hash(code)
        with self.db.begin() as conn:
            row = fetch_one(
                conn,
                "SELECT code_hash, user_id, workspace_id, device_name, public_key, consumed_at, attempts, expires_at "
                "FROM pairing_code WHERE code_hash = :h",
                {"h": digest},
            )
            if row is None:
                raise DeviceError("pairing code is not valid", status=404)
            if row["consumed_at"] is not None:
                raise DeviceStateError("pairing code has already been used")
            if row["expires_at"] <= datetime.datetime.now(datetime.timezone.utc):
                raise DeviceStateError("pairing code has expired", status=410)
            # psycopg returns uuid columns as UUID objects, so compare as text.
            if str(row["workspace_id"]) != str(workspace_id) or str(row["user_id"]) != str(approver_id):
                # Someone else's code: count the attempt, do not leak the owner.
                execute(
                    conn,
                    "UPDATE pairing_code SET attempts = attempts + 1 WHERE code_hash = :h",
                    {"h": digest},
                )
                execute(
                    conn,
                    "DELETE FROM pairing_code WHERE code_hash = :h AND attempts >= :max",
                    {"h": digest, "max": MAX_CODE_ATTEMPTS},
                )
                raise DeviceError("pairing code is not valid", status=404)

            public_key = row["public_key"]
            device_id = new_id()
            fingerprint_value = fingerprint(public_key)
            execute(
                conn,
                "INSERT INTO device (id, workspace_id, owner_id, name, public_key, fingerprint, state, approved_at) "
                "VALUES (:id, :w, :o, :n, :k, :f, 'approved', now())",
                {
                    "id": device_id,
                    "w": workspace_id,
                    "o": approver_id,
                    "n": row["device_name"],
                    "k": public_key,
                    "f": fingerprint_value,
                },
            )
            execute(
                conn,
                "UPDATE pairing_code SET consumed_at = now() WHERE code_hash = :h",
                {"h": digest},
            )
            device = self._get(conn, device_id)
        return _describe(device)

    # -- lifecycle -------------------------------------------------------
    def approve(self, *, device_id: str, workspace_id: str) -> dict:
        with self.db.begin() as conn:
            device = self._get(conn, device_id)
            if device.workspace_id != workspace_id:
                raise DeviceNotFound()
            if device.state == "revoked":
                raise DeviceStateError("a revoked device cannot be approved again")
            execute(
                conn,
                "UPDATE device SET state = 'approved', approved_at = now() WHERE id = :id",
                {"id": device_id},
            )
            device = self._get(conn, device_id)
        return _describe(device)

    def revoke(self, *, device_id: str, workspace_id: str) -> dict:
        with self.db.begin() as conn:
            device = self._get(conn, device_id)
            if device.workspace_id != workspace_id:
                raise DeviceNotFound()
            execute(
                conn,
                "UPDATE device SET state = 'revoked', revoked_at = now() WHERE id = :id",
                {"id": device_id},
            )
            device = self._get(conn, device_id)
        return _describe(device)

    def list(self, *, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT * FROM device WHERE workspace_id = :w ORDER BY created_at DESC",
                {"w": workspace_id},
            )
        return [_describe_row(row) for row in rows]

    def require_usable(self, connection: Connection, *, device_id: str, workspace_id: str) -> Device:
        device = self._get(connection, device_id)
        if device.workspace_id != workspace_id:
            raise DeviceNotFound()
        if device.state != "approved":
            raise DeviceStateError(f"device is {device.state}", status=403)
        return device

    def load(self, *, device_id: str) -> Device:
        with self.db.read() as conn:
            return self._get(conn, device_id)

    def _get(self, connection: Connection, device_id: str) -> Device:
        row = fetch_one(connection, "SELECT * FROM device WHERE id = :id", {"id": device_id})
        if row is None:
            raise DeviceNotFound()
        return Device(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            owner_id=str(row["owner_id"]),
            name=row["name"],
            public_key=row["public_key"],
            fingerprint=row["fingerprint"],
            state=row["state"],
            created_at=row["created_at"],
            approved_at=row["approved_at"],
            revoked_at=row["revoked_at"],
        )

    @staticmethod
    def _check_key(public_key: str) -> None:
        import base64

        try:
            raw = base64.b64decode(public_key, validate=True)
        except Exception as exc:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 233, sys.exc_info()[1])
            raise DeviceError("public key is not base64") from exc
        if len(raw) != PUBLIC_KEY_BYTES:
            raise DeviceError("public key must be a 32-byte Ed25519 key")


def _describe(device: Device) -> dict:
    return {
        "deviceId": device.id,
        "workspaceId": device.workspace_id,
        "name": device.name,
        "fingerprint": device.fingerprint,
        "state": device.state,
        "createdAt": device.created_at.isoformat(),
        "approvedAt": None if device.approved_at is None else device.approved_at.isoformat(),
        "revokedAt": None if device.revoked_at is None else device.revoked_at.isoformat(),
    }


def _describe_row(row: dict) -> dict:
    return {
        "deviceId": row["id"],
        "workspaceId": row["workspace_id"],
        "name": row["name"],
        "fingerprint": row["fingerprint"],
        "state": row["state"],
        "createdAt": row["created_at"].isoformat(),
        "approvedAt": None if row["approved_at"] is None else row["approved_at"].isoformat(),
        "revokedAt": None if row["revoked_at"] is None else row["revoked_at"].isoformat(),
    }
