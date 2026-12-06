"""Registration, login, sessions and password reset.

Rules that the tests pin down:
* Registering an address that already exists is **indistinguishable** from a fresh
  registration (same status, same body) - there is no account enumeration oracle.
* Login failures are counted per address and per client hint; after
  `settings.login_attempts_per_15m` failures within 15 minutes the account is
  temporarily locked and the caller gets 429 with `retry_after`. The error text for a
  wrong password and an unknown address is identical.
* Session tokens are random, returned once, and only their sha256 is stored.
* Password reset never reveals whether the address exists and the token is single-use
  with a short TTL.
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.engine import Connection

from .security import (
    SecurityError,
    hash_password,
    new_csrf_token,
    new_token,
    token_hash,
    verify_password,
)
from .settings import Settings
from .store import Database, NotFound, execute, fetch_one, new_id

GENERIC_LOGIN_ERROR = "The email or password is incorrect"
GENERIC_RESET_MESSAGE = "If that address is registered, a reset link has been sent"


class AuthError(RuntimeError):
    """Authentication failed (401) or was throttled (429)."""

    def __init__(self, message: str, *, status: int = 401, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class RegistrationError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Session:
    session_id: str
    user_id: str
    token: str
    csrf_token: str
    expires_at: float


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def normalise_email(email: str) -> str:
    value = (email or "").strip().lower()
    if "@" not in value or len(value) > 254 or " " in value:
        raise RegistrationError("email is not valid", status=400)
    return value


class AuthService:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings

    # -- registration ----------------------------------------------------
    def register(self, email: str, password: str) -> dict:
        """Create the user, a personal workspace and the owner membership."""

        key = normalise_email(email)
        try:
            password_hash = hash_password(password)
        except SecurityError as exc:
            raise RegistrationError(str(exc), status=400) from None

        with self.db.begin() as conn:
            existing = fetch_one(conn, "SELECT id FROM app_user WHERE email_key = :k", {"k": key})
            if existing is not None:
                # Deliberately silent: the caller cannot tell this from a new signup.
                return {"status": "accepted"}
            user_id = new_id()
            workspace_id = new_id()
            # Operator status is granted at registration only when the deployment
            # owner pre-listed this address in RF_OPERATOR_EMAILS. The role lives in
            # the database (app_user.is_operator) so it can be granted or revoked
            # with a single UPDATE afterwards; the env list is just the seed.
            seeded_operator = key in {item.strip().lower() for item in self.settings.operator_emails}
            execute(
                conn,
                "INSERT INTO app_user (id, email, email_key, password_hash, is_operator) "
                "VALUES (:id, :email, :k, :hash, :op)",
                {"id": user_id, "email": email.strip(), "k": key, "hash": password_hash, "op": seeded_operator},
            )
            execute(
                conn,
                "INSERT INTO workspace (id, name, kind, owner_id) VALUES (:id, :name, 'personal', :owner)",
                {"id": workspace_id, "name": "Personal workspace", "owner": user_id},
            )
            execute(
                conn,
                "INSERT INTO membership (workspace_id, user_id, role) VALUES (:w, :u, 'owner')",
                {"w": workspace_id, "u": user_id},
            )
        return {"status": "accepted"}

    # -- login -----------------------------------------------------------
    def _recent_failures(self, conn: Connection, key: str, window_minutes: int = 15) -> int:
        return int(
            fetch_one(
                conn,
                "SELECT count(*) AS n FROM login_attempt "
                "WHERE email_key = :k AND succeeded = false "
                "AND attempted_at > now() - (:w || ' minutes')::interval",
                {"k": key, "w": str(window_minutes)},
            )["n"]
        )

    def _client_failures(self, conn: Connection, client_hint: str, window_minutes: int = 15) -> int:
        """Failures recorded with the same client hint (IP-like), regardless of address.

        Without this an attacker can lock any address out by feeding it `limit`
        wrong passwords (S-03). The client-scoped counter caps how many distinct
        addresses one client can hurt in a window.
        """

        if not client_hint:
            return 0
        return int(
            fetch_one(
                conn,
                "SELECT count(*) AS n FROM login_attempt "
                "WHERE client_hint = :c AND succeeded = false "
                "AND attempted_at > now() - (:w || ' minutes')::interval",
                {"c": client_hint[:64], "w": str(window_minutes)},
            )["n"]
        )

    def _record_attempt(self, conn: Connection, key: str, ok: bool, client_hint: str = "") -> None:
        execute(
            conn,
            "INSERT INTO login_attempt (email_key, succeeded, client_hint) VALUES (:k, :ok, :c)",
            {"k": key, "ok": ok, "c": (client_hint or "")[:64]},
        )

    def login(self, email: str, password: str, *, client_hint: str = "") -> tuple[Session, dict]:
        try:
            key = normalise_email(email)
        except RegistrationError:
            # Unknown-format addresses take the same path as wrong credentials.
            raise AuthError(GENERIC_LOGIN_ERROR) from None

        with self.db.begin() as conn:
            failures = self._recent_failures(conn, key)
            if failures >= self.settings.login_attempts_per_15m:
                raise AuthError(
                    "Too many attempts, try again later", status=429, retry_after=900
                )
            # S-03: also cap what one client can do across addresses, so feeding
            # wrong passwords to many accounts cannot mass-lock them.
            client_cap = max(1, self.settings.login_attempts_per_15m * 3)
            if self._client_failures(conn, client_hint) >= client_cap:
                raise AuthError(
                    "Too many attempts, try again later", status=429, retry_after=900
                )
            user = fetch_one(
                conn,
                "SELECT id, password_hash, locked_until FROM app_user WHERE email_key = :k",
                {"k": key},
            )
            if user is not None and user["locked_until"] is not None:
                if user["locked_until"] > _now():
                    raise AuthError(
                        "Too many attempts, try again later", status=429, retry_after=900
                    )

            ok = user is not None and verify_password(password, user["password_hash"])
            self._record_attempt(conn, key, ok, client_hint)
            if not ok:
                if user is not None and failures + 1 >= self.settings.login_attempts_per_15m:
                    execute(
                        conn,
                        "UPDATE app_user SET locked_until = now() + interval '15 minutes' WHERE id = :id",
                        {"id": user["id"]},
                    )
                # The attempt row must survive the rejection, so the error is raised
                # after the transaction commits (otherwise the counter never grows).
                rejected = True
            else:
                rejected = False
                token = new_token()
                csrf = new_csrf_token()
                session_id = new_id()
                expires = _now() + datetime.timedelta(minutes=self.settings.session_minutes)
                execute(
                    conn,
                    "INSERT INTO session (id, user_id, token_hash, csrf_token, expires_at, user_agent, ip_hint) "
                    "VALUES (:id, :user, :hash, :csrf, :exp, :ua, :ip)",
                    {
                        "id": session_id,
                        "user": user["id"],
                        "hash": token_hash(token),
                        "csrf": csrf,
                        "exp": expires,
                        "ua": client_hint[:200],
                        "ip": client_hint[:64],
                    },
                )
                execute(
                    conn, "UPDATE app_user SET locked_until = NULL WHERE id = :id", {"id": user["id"]}
                )
                profile = {
                    "userId": user["id"],
                    "csrfToken": csrf,
                    "workspaces": [
                        dict(row)
                        for row in _memberships(conn, user["id"])
                    ],
                }
        if rejected:
            raise AuthError(GENERIC_LOGIN_ERROR)
        return (
            Session(
                session_id=session_id,
                user_id=user["id"],
                token=token,
                csrf_token=csrf,
                expires_at=expires.timestamp(),
            ),
            profile,
        )

    # -- session validation ---------------------------------------------
    def authenticate(self, token: str) -> dict:
        if not token:
            raise AuthError("missing session", status=401)
        digest = token_hash(token)
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT s.id, s.user_id, s.csrf_token, s.expires_at, s.revoked_at "
                "FROM session s WHERE s.token_hash = :h",
                {"h": digest},
            )
            if row is None or row["revoked_at"] is not None:
                raise AuthError("session is not valid", status=401)
            if row["expires_at"] <= _now():
                raise AuthError("session has expired", status=401)
            workspaces = _memberships(conn, row["user_id"])
            owner = fetch_one(
                conn,
                "SELECT email, is_operator FROM app_user WHERE id = :u",
                {"u": row["user_id"]},
            )
        return {
            "sessionId": str(row["id"]),
            "userId": str(row["user_id"]),
            "email": None if owner is None else owner["email"],
            "isOperator": bool(owner is not None and owner["is_operator"]),
            "csrfToken": row["csrf_token"],
            "workspaces": workspaces,
        }

    def logout(self, token: str) -> None:
        with self.db.begin() as conn:
            execute(
                conn,
                "UPDATE session SET revoked_at = now() WHERE token_hash = :h AND revoked_at IS NULL",
                {"h": token_hash(token)},
            )

    # -- password reset ---------------------------------------------------
    def request_reset(self, email: str) -> dict:
        try:
            key = normalise_email(email)
        except RegistrationError:
            return {"status": "accepted", "message": GENERIC_RESET_MESSAGE}
        token = new_token(24)
        with self.db.begin() as conn:
            user = fetch_one(conn, "SELECT id FROM app_user WHERE email_key = :k", {"k": key})
            if user is not None:
                execute(
                    conn,
                    "UPDATE app_user SET reset_token = :t, "
                    "reset_expires = now() + interval '30 minutes' WHERE id = :id",
                    {"t": token_hash(token), "id": user["id"]},
                )
        # The caller never learns whether the address existed; in a real deployment the
        # token would leave through email. Tests read it from the database directly.
        return {"status": "accepted", "message": GENERIC_RESET_MESSAGE}

    def complete_reset(self, token: str, new_password: str) -> None:
        digest = token_hash(token)
        try:
            password_hash = hash_password(new_password)
        except SecurityError as exc:
            raise RegistrationError(str(exc), status=400) from None
        with self.db.begin() as conn:
            user = fetch_one(
                conn,
                "SELECT id FROM app_user WHERE reset_token = :t AND reset_expires > now()",
                {"t": digest},
            )
            if user is None:
                raise AuthError("reset token is not valid", status=400)
            execute(
                conn,
                "UPDATE app_user SET password_hash = :h, reset_token = NULL, reset_expires = NULL "
                "WHERE id = :id",
                {"h": password_hash, "id": user["id"]},
            )
            # Every existing session dies with the old password.
            execute(
                conn,
                "UPDATE session SET revoked_at = now() WHERE user_id = :id AND revoked_at IS NULL",
                {"id": user["id"]},
            )


def _memberships(conn: Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        text_query(),
        {"u": user_id},
    )
    return [
        {
            "workspaceId": row._mapping["workspace_id"],
            "name": row._mapping["name"],
            "kind": row._mapping["kind"],
            "role": row._mapping["role"],
        }
        for row in rows
    ]


def text_query() -> object:
    from sqlalchemy import text

    return text(
        "SELECT m.workspace_id, m.role, w.name, w.kind "
        "FROM membership m JOIN workspace w ON w.id = m.workspace_id "
        "WHERE m.user_id = :u ORDER BY w.created_at"
    )
