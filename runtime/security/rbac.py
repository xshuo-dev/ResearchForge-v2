"""RC21.3 project-level RBAC.

The sidecar is a local, single-user service by default, so the launch user is
seeded as an ``admin`` and as ``owner`` of every pre-existing project. That
backfill is what keeps the upgrade from locking a user out of their own data.

Everything else is deny-by-default: an unknown principal, a non-member, or a
member with an insufficient role is refused and the refusal is written to
``permission_audit``. Enforcement lives on the server (not the UI), so hiding a
button is never the security boundary.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

LOCAL_OWNER = "local-owner"

ROLE_ORDER = {"viewer": 1, "editor": 2, "owner": 3}
ADMIN_ROLE = "admin"


class RBACError(ValueError):
    """Raised when an identity or permission operation is invalid."""


class PermissionDenied(RBACError):
    """Raised when a principal lacks the required role."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _row(cursor: sqlite3.Cursor) -> dict[str, Any] | None:
    row = cursor.fetchone()
    return dict(row) if row is not None else None


class RBACService:
    def __init__(self, store: Any) -> None:
        self.store = store

    @property
    def _conn(self) -> sqlite3.Connection:
        return self.store.conn

    # ------------------------------------------------------------- identities
    def ensure_local_owner(self) -> dict[str, Any]:
        """Seed the launch principal. Idempotent; safe on every start."""
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO users (user_id, display_name, role, created_at)"
                " VALUES (?,?,?,?)",
                (LOCAL_OWNER, "Local Owner", ADMIN_ROLE, _now()),
            )
        return self.get_user(LOCAL_OWNER)

    def create_user(self, user_id: str, display_name: str = "", role: str = "member") -> dict[str, Any]:
        user_id = (user_id or "").strip()
        if not user_id or len(user_id) > 120:
            raise RBACError("user_id must be 1-120 characters")
        if role not in {"admin", "member"}:
            raise RBACError(f"unknown user role: {role}")
        existing = self._conn.execute(
            "SELECT 1 FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        if existing is not None:
            raise RBACError(f"duplicate user id: {user_id}")
        with self._conn:
            self._conn.execute(
                "INSERT INTO users (user_id, display_name, role, created_at) VALUES (?,?,?,?)",
                (user_id, display_name or user_id, role, _now()),
            )
        return self.get_user(user_id)

    def get_user(self, user_id: str) -> dict[str, Any]:
        row = _row(self._conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)))
        if row is None:
            raise RBACError(f"unknown user: {user_id}")
        return row

    def list_users(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self._conn.execute("SELECT * FROM users ORDER BY created_at, user_id")
        ]

    def resolve(self, principal: str) -> dict[str, Any]:
        """Map a request principal to a user, defaulting to the launch owner."""
        user_id = (principal or "").strip() or LOCAL_OWNER
        return self.get_user(user_id)

    def is_admin(self, user_id: str) -> bool:
        row = self._conn.execute("SELECT role FROM users WHERE user_id=?", (user_id,)).fetchone()
        return bool(row) and str(row["role"]) == ADMIN_ROLE

    # ------------------------------------------------------------- membership
    def grant(self, project_id: str, user_id: str, role: str) -> dict[str, Any]:
        if role not in ROLE_ORDER:
            raise RBACError(f"unknown project role: {role}")
        self.get_user(user_id)
        with self._conn:
            self._conn.execute(
                "INSERT INTO project_members (project_id, user_id, role, created_at)"
                " VALUES (?,?,?,?)"
                " ON CONFLICT(project_id, user_id) DO UPDATE SET role=excluded.role",
                (project_id, user_id, role, _now()),
            )
        return {"projectId": project_id, "userId": user_id, "role": role}

    def revoke(self, project_id: str, user_id: str) -> dict[str, Any]:
        if user_id == LOCAL_OWNER:
            raise RBACError("the local owner cannot be removed from a project")
        with self._conn:
            cursor = self._conn.execute(
                "DELETE FROM project_members WHERE project_id=? AND user_id=?",
                (project_id, user_id),
            )
        if cursor.rowcount == 0:
            raise RBACError(f"user {user_id} is not a member of {project_id}")
        return {"projectId": project_id, "userId": user_id, "removed": True}

    def list_members(self, project_id: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self._conn.execute(
                "SELECT * FROM project_members WHERE project_id=? ORDER BY created_at, user_id",
                (project_id,),
            )
        ]

    def role_for(self, project_id: str, user_id: str) -> str:
        row = self._conn.execute(
            "SELECT role FROM project_members WHERE project_id=? AND user_id=?",
            (project_id, user_id),
        ).fetchone()
        return str(row["role"]) if row else ""

    def visible_projects(self, user_id: str) -> set[str] | None:
        """Project ids a principal may see, or ``None`` for unrestricted admins."""
        if self.is_admin(user_id):
            return None
        return {
            str(row["project_id"])
            for row in self._conn.execute(
                "SELECT project_id FROM project_members WHERE user_id=?", (user_id,)
            )
        }

    # ------------------------------------------------------------- enforcement
    def require(self, project_id: str, user_id: str, need: str = "view") -> None:
        label = need
        need = {"view": "viewer", "edit": "editor", "manage": "owner"}.get(need, need)
        if need not in ROLE_ORDER:
            raise RBACError(f"unknown permission: {need}")
        role = self.role_for(project_id, user_id)
        allowed = bool(role) and ROLE_ORDER[role] >= ROLE_ORDER[need]
        if not allowed and self.is_admin(user_id):
            allowed = True
        self._audit(user_id, project_id, label, allowed, role or "none")
        if not allowed:
            raise PermissionDenied(
                f"user {user_id} lacks {label} permission on project {project_id}"
            )

    def _audit(self, user_id: str, project_id: str, action: str, allowed: bool, reason: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO permission_audit"
                " (audit_id, user_id, project_id, action, allowed, reason, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    "perm_" + uuid.uuid4().hex[:16],
                    user_id,
                    project_id,
                    action,
                    1 if allowed else 0,
                    reason,
                    _now(),
                ),
            )

    def audit_log(self, project_id: str = "", limit: int = 100) -> list[dict[str, Any]]:
        return self._list_audit(project_id, limit)

    def record_denial(self, user_id: str, scope: str, action: str, reason: str) -> None:
        """Record a refusal that is not project-scoped (e.g. admin-only routes)."""
        self._audit(user_id, scope, action, False, reason)

    def _list_audit(self, project_id: str = "", limit: int = 100) -> list[dict[str, Any]]:
        if project_id:
            rows = self._conn.execute(
                "SELECT * FROM permission_audit WHERE project_id=?"
                " ORDER BY created_at DESC, audit_id DESC LIMIT ?",
                (project_id, int(limit)),
            )
        else:
            rows = self._conn.execute(
                "SELECT * FROM permission_audit ORDER BY created_at DESC, audit_id DESC LIMIT ?",
                (int(limit),),
            )
        return [dict(row) for row in rows]
