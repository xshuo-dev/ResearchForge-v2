"""Data export and account deletion (P6-16).

An export is assembled from the rows that belong to *this* user, and a deletion removes
them while keeping an audit trail that says it happened. Three deliberate limitations,
each stated rather than hidden:

1. A deletion removes the account, its sessions and its own workspace memberships. Data
   inside a workspace that other people still use is not deleted: that would destroy
   someone else's work.
2. The export contains no secrets: no password hashes, no session tokens, no BYOK
   ciphertext.
3. Objects already synchronised to a desktop device are outside this server's reach.
   The export lists what the server knows and says so.
"""

from __future__ import annotations

import json
import pathlib

from ..cloud.store import Database, execute, fetch_all, fetch_one, new_id

EXPORT_VERSION = 1
EXCLUDES = (
    "password hash",
    "session tokens",
    "BYOK ciphertext",
    "files already on a device",
)


class PrivacyError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class PrivacyPortal:
    def __init__(self, db: Database, *, export_dir: pathlib.Path):
        self.db = db
        self.export_dir = pathlib.Path(export_dir)

    # -- export ----------------------------------------------------------
    def export(self, *, user_id: str) -> dict:
        payload = self._collect(user_id)
        # The artifact itself says what it leaves out: a file handed to a user must not
        # look complete when it is not.
        payload["excludes"] = list(EXCLUDES)
        target_dir = self.export_dir / "exports"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"export-{user_id}-{new_id()[:8]}.json"
        target.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        with self.db.begin() as conn:
            request_id = new_id()
            execute(
                conn,
                "INSERT INTO privacy_request (id, user_id, workspace_id, kind, state, artifact_path, completed_at) "
                "VALUES (:i, :u, NULL, 'export', 'completed', :p, now())",
                {"i": request_id, "u": user_id, "p": str(target)},
            )
        return {
            "requestId": request_id,
            "kind": "export",
            "state": "completed",
            "artifact": str(target),
            "bytes": target.stat().st_size,
            "counts": {key: len(value) for key, value in payload.items() if isinstance(value, list)},
            "excludes": list(EXCLUDES),
        }

    def _collect(self, user_id: str) -> dict:
        with self.db.read() as conn:
            user = fetch_one(
                conn,
                "SELECT id, email, created_at FROM app_user WHERE id = :u",
                {"u": user_id},
            )
            if user is None:
                raise PrivacyError(f"user {user_id!r} does not exist", status=404)
            memberships = fetch_all(
                conn,
                "SELECT m.workspace_id, m.role, w.name FROM membership m "
                "JOIN workspace w ON w.id = m.workspace_id WHERE m.user_id = :u ORDER BY m.created_at",
                {"u": user_id},
            )
            workspaces = [str(item["workspace_id"]) for item in memberships]
            devices = fetch_all(
                conn,
                "SELECT name, state, fingerprint, created_at FROM device WHERE owner_id = :u",
                {"u": user_id},
            )
            sessions = fetch_all(
                conn,
                "SELECT created_at, expires_at, revoked_at FROM session WHERE user_id = :u",
                {"u": user_id},
            )
            ledger = fetch_all(
                conn,
                "SELECT workspace_id, delta, reason, created_at FROM credit_entry "
                "WHERE workspace_id = ANY(:w) ORDER BY id",
                {"w": workspaces or ["00000000-0000-0000-0000-000000000000"]},
            )
            orders = fetch_all(
                conn,
                "SELECT workspace_id, plan_id, amount_cents, state, created_at FROM plan_order "
                "WHERE workspace_id = ANY(:w) ORDER BY created_at",
                {"w": workspaces or ["00000000-0000-0000-0000-000000000000"]},
            )
        return {
            "version": EXPORT_VERSION,
            "user": {
                "userId": str(user["id"]),
                "email": str(user["email"]),
                "createdAt": user["created_at"].isoformat(),
            },
            "memberships": [
                {
                    "workspaceId": str(item["workspace_id"]),
                    "role": str(item["role"]),
                    "workspaceName": str(item["name"]),
                }
                for item in memberships
            ],
            "devices": [
                {
                    "name": str(item["name"]),
                    "state": str(item["state"]),
                    "fingerprint": None if item["fingerprint"] is None else str(item["fingerprint"]),
                    "createdAt": item["created_at"].isoformat(),
                }
                for item in devices
            ],
            "sessions": [
                {
                    "createdAt": item["created_at"].isoformat(),
                    "expiresAt": item["expires_at"].isoformat(),
                    "revokedAt": None if item["revoked_at"] is None else item["revoked_at"].isoformat(),
                }
                for item in sessions
            ],
            "ledgerEntries": [
                {
                    "workspaceId": str(item["workspace_id"]),
                    "delta": int(item["delta"]),
                    "reason": str(item["reason"]),
                    "createdAt": item["created_at"].isoformat(),
                }
                for item in ledger
            ],
            "orders": [
                {
                    "workspaceId": str(item["workspace_id"]),
                    "planId": str(item["plan_id"]),
                    "amountCents": int(item["amount_cents"]),
                    "state": str(item["state"]),
                    "createdAt": item["created_at"].isoformat(),
                }
                for item in orders
            ],
            "retention": self.retention(),
        }

    # -- deletion --------------------------------------------------------
    def delete(self, *, user_id: str) -> dict:
        with self.db.begin() as conn:
            user = fetch_one(conn, "SELECT id FROM app_user WHERE id = :u FOR UPDATE", {"u": user_id})
            if user is None:
                raise PrivacyError(f"user {user_id!r} does not exist", status=404)
            owned = fetch_all(
                conn,
                "SELECT id FROM workspace WHERE owner_id = :u",
                {"u": user_id},
            )
            shared = fetch_all(
                conn,
                "SELECT w.id FROM workspace w JOIN membership m ON m.workspace_id = w.id "
                "WHERE m.user_id = :u AND w.owner_id <> :u",
                {"u": user_id},
            )
            execute(conn, "DELETE FROM session WHERE user_id = :u", {"u": user_id})
            execute(conn, "DELETE FROM membership WHERE user_id = :u", {"u": user_id})
            execute(conn, "DELETE FROM device WHERE owner_id = :u", {"u": user_id})
            execute(conn, "DELETE FROM byok_key WHERE user_id = :u", {"u": user_id})
            # A workspace with other members survives by handing ownership to one of
            # them; a workspace nobody else can see belongs to this person and goes with
            # the account. Both cases are reported instead of being guessed by the reader.
            transferred: list[dict] = []
            deleted: list[str] = []
            for item in owned:
                workspace_id = str(item["id"])
                heir = fetch_one(
                    conn,
                    "SELECT user_id FROM membership WHERE workspace_id = :w ORDER BY created_at LIMIT 1",
                    {"w": workspace_id},
                )
                if heir is None:
                    execute(conn, "DELETE FROM workspace WHERE id = :w", {"w": workspace_id})
                    deleted.append(workspace_id)
                    continue
                execute(
                    conn,
                    "UPDATE workspace SET owner_id = :o WHERE id = :w",
                    {"o": str(heir["user_id"]), "w": workspace_id},
                )
                execute(
                    conn,
                    "UPDATE membership SET role = 'owner' WHERE workspace_id = :w AND user_id = :o",
                    {"w": workspace_id, "o": str(heir["user_id"])},
                )
                transferred.append({"workspaceId": workspace_id, "newOwner": str(heir["user_id"])})
            cancelled = fetch_all(
                conn,
                "UPDATE subscription SET state = 'cancelled', updated_at = now() "
                "WHERE workspace_id = ANY(:w) AND state = 'active' RETURNING workspace_id",
                {"w": [item["workspaceId"] for item in transferred] + [str(i["id"]) for i in owned]},
            )
            execute(conn, "DELETE FROM app_user WHERE id = :u", {"u": user_id})
            request_id = new_id()
            execute(
                conn,
                "INSERT INTO privacy_request (id, user_id, workspace_id, kind, state, completed_at, note) "
                "VALUES (:i, :u, NULL, 'delete', 'completed', now(), :n)",
                {
                    "i": request_id,
                    "u": user_id,
                    "n": (
                        f"deleted account; transferred {len(transferred)} owned workspace(s), "
                        f"deleted {len(deleted)} empty one(s), left {len(shared)} shared one(s)"
                    ),
                },
            )
        return {
            "requestId": request_id,
            "kind": "delete",
            "state": "completed",
            "ownedWorkspacesTransferred": transferred,
            "ownedWorkspacesDeleted": deleted,
            "sharedWorkspacesLeft": [str(item["id"]) for item in shared],
            "cancelledSubscriptions": [str(item["workspace_id"]) for item in cancelled],
            "reason": (
                "a workspace with other members is transferred to one of them; a workspace only "
                "this account could see is deleted; shared membership rows are removed"
            ),
        }

    # -- policy ----------------------------------------------------------
    @staticmethod
    def retention() -> dict:
        return {
            "sessions": "expire after the configured session window; revoked rows are kept for 30 days for audit",
            "loginAttempts": "30 days",
            "usageHolds": "kept while the billing period is open, then aggregated",
            "deletion": "removes the account, sessions, memberships, devices and BYOK keys; audit rows remain",
            "note": "no automated purge job runs in this build: retention describes policy, not an implemented cron",
        }
