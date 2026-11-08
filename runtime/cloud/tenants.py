"""Tenant isolation policy.

Every request that touches workspace data goes through `TenantPolicy`. The rule is
deliberately blunt: **no membership, no data** - there is no "admin sees everything"
path in this layer and no implicit default workspace. Object keys and file paths are
keyed by workspace, so a cross-tenant read has to fail twice before it can succeed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from sqlalchemy.engine import Connection

from .store import Database, fetch_all, fetch_one

ROLES_ORDER = {"owner": 3, "admin": 2, "member": 1}


class TenantError(RuntimeError):
    """The caller is authenticated but not allowed to touch this workspace."""

    status = 403

    def __init__(self, message: str = "not a member of this workspace", *, status: int | None = None):
        super().__init__(message)
        if status is not None:
            self.status = status


@dataclass(frozen=True)
class Membership:
    workspace_id: str
    user_id: str
    role: str


class TenantPolicy:
    def __init__(self, db: Database):
        self.db = db

    def membership(
        self, connection: Connection, user_id: str, workspace_id: str
    ) -> Membership | None:
        row = fetch_one(
            connection,
            "SELECT workspace_id, user_id, role FROM membership "
            "WHERE user_id = :u AND workspace_id = :w",
            {"u": user_id, "w": workspace_id},
        )
        return None if row is None else Membership(**row)

    def require(
        self,
        connection: Connection,
        user_id: str,
        workspace_id: str,
        *,
        roles: Iterable[str] = ("owner", "admin", "member"),
    ) -> Membership:
        if not workspace_id:
            raise TenantError("workspace is required")
        membership = self.membership(connection, user_id, workspace_id)
        if membership is None:
            raise TenantError()
        allowed = set(roles)
        if membership.role not in allowed:
            raise TenantError(f"role {membership.role!r} is not allowed here")
        return membership

    def require_workspace(self, user_id: str, workspace_id: str, *, roles: Sequence[str] = ()) -> Membership:
        with self.db.read() as connection:
            return self.require(
                connection, user_id, workspace_id, roles=roles or ("owner", "admin", "member")
            )

    def workspaces_for(self, user_id: str) -> list[dict]:
        with self.db.read() as connection:
            return fetch_all(
                connection,
                "SELECT m.workspace_id AS \"workspaceId\", w.name, w.kind, m.role "
                "FROM membership m JOIN workspace w ON w.id = m.workspace_id "
                "WHERE m.user_id = :u ORDER BY w.created_at",
                {"u": user_id},
            )

    def add_member(
        self, connection: Connection, *, actor_id: str, workspace_id: str, user_id: str, role: str
    ) -> None:
        self.require(connection, actor_id, workspace_id, roles=("owner", "admin"))
        if role not in ROLES_ORDER:
            raise TenantError(f"unknown role {role!r}", status=400)
        target = fetch_one(connection, "SELECT id FROM app_user WHERE id = :u", {"u": user_id})
        if target is None:
            raise TenantError("user does not exist", status=404)
        connection.execute(
            _text(
                "INSERT INTO membership (workspace_id, user_id, role) VALUES (:w, :u, :r) "
                "ON CONFLICT (workspace_id, user_id) DO UPDATE SET role = EXCLUDED.role"
            ),
            {"w": workspace_id, "u": user_id, "r": role},
        )


def _text(sql: str):
    from sqlalchemy import text

    return text(sql)
