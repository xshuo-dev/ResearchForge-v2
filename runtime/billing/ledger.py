"""Append-only credit ledger (P6-02).

Every balance is the sum of the entries, so a corrupted balance is impossible by
construction: there is no balance column to drift. Entries are identified by an
idempotency key per workspace, which is what makes a retried webhook or a retried
grant a no-op instead of a double credit.
"""

from __future__ import annotations

from ..cloud.store import Database, execute, fetch_all, fetch_one


class LedgerError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class InsufficientCredits(LedgerError):
    def __init__(self, available: int, requested: int):
        super().__init__(f"insufficient credits: available {available}, requested {requested}", status=402)
        self.available = available
        self.requested = requested


class CreditLedger:
    def __init__(self, db: Database):
        self.db = db

    def balance(self, *, workspace_id: str) -> int:
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT COALESCE(SUM(delta), 0) AS total FROM credit_entry WHERE workspace_id = :w",
                {"w": workspace_id},
            )
        return int(row["total"] if row is not None else 0)

    def entries(self, *, workspace_id: str, limit: int = 100) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT delta, reason, idempotency_key, request_id, created_at FROM credit_entry "
                "WHERE workspace_id = :w ORDER BY id DESC LIMIT :l",
                {"w": workspace_id, "l": max(1, min(500, limit))},
            )
        return [
            {
                "delta": int(row["delta"]),
                "reason": str(row["reason"]),
                "idempotencyKey": str(row["idempotency_key"]),
                "requestId": None if row["request_id"] is None else str(row["request_id"]),
                "createdAt": row["created_at"].isoformat(),
            }
            for row in rows
        ]

    def record(
        self,
        *,
        workspace_id: str,
        delta: int,
        reason: str,
        idempotency_key: str,
        request_id: str | None = None,
        allow_overdraft: bool = False,
    ) -> dict:
        """Append one entry. Replaying the same key returns the original outcome."""

        if not idempotency_key:
            raise LedgerError("an idempotency key is required")
        if delta == 0:
            raise LedgerError("a zero-credit entry is meaningless")
        if not allow_overdraft and delta < 0:
            raise LedgerError("negative entries must go through spend()")
        with self.db.begin() as conn:
            # The unique constraint is the idempotency primitive, not a read-then-write:
            # two concurrent retries both reach the INSERT, and exactly one wins.
            inserted = fetch_one(
                conn,
                "INSERT INTO credit_entry (workspace_id, delta, reason, idempotency_key, request_id) "
                "VALUES (:w, :d, :r, :k, :q) "
                "ON CONFLICT (workspace_id, idempotency_key) DO NOTHING RETURNING delta, reason",
                {
                    "w": workspace_id,
                    "d": int(delta),
                    "r": reason[:200],
                    "k": idempotency_key[:200],
                    "q": request_id,
                },
            )
            if inserted is None:
                existing = fetch_one(
                    conn,
                    "SELECT delta, reason FROM credit_entry WHERE workspace_id = :w AND idempotency_key = :k",
                    {"w": workspace_id, "k": idempotency_key},
                )
                return {
                    "applied": False,
                    "duplicate": True,
                    "delta": int(existing["delta"]) if existing else int(delta),
                    "reason": str(existing["reason"]) if existing else reason,
                    "balance": self._balance_in(conn, workspace_id),
                }
            balance = self._balance_in(conn, workspace_id)
        return {"applied": True, "duplicate": False, "delta": int(delta), "reason": reason, "balance": balance}

    def grant(self, *, workspace_id: str, credits: int, reason: str, idempotency_key: str) -> dict:
        if credits <= 0:
            raise LedgerError("a grant must be positive")
        return self.record(
            workspace_id=workspace_id,
            delta=credits,
            reason=reason,
            idempotency_key=idempotency_key,
            allow_overdraft=True,
        )

    def spend(
        self,
        *,
        workspace_id: str,
        credits: int,
        reason: str,
        idempotency_key: str,
        request_id: str | None = None,
    ) -> dict:
        if credits <= 0:
            raise LedgerError("a charge must be positive")
        with self.db.begin() as conn:
            available = self._balance_in(conn, workspace_id)
            inserted = fetch_one(
                conn,
                "INSERT INTO credit_entry (workspace_id, delta, reason, idempotency_key, request_id) "
                "VALUES (:w, :d, :r, :k, :q) "
                "ON CONFLICT (workspace_id, idempotency_key) DO NOTHING RETURNING delta",
                {
                    "w": workspace_id,
                    "d": -int(credits),
                    "r": reason[:200],
                    "k": idempotency_key[:200],
                    "q": request_id,
                },
            )
            if inserted is None:
                existing = fetch_one(
                    conn,
                    "SELECT delta FROM credit_entry WHERE workspace_id = :w AND idempotency_key = :k",
                    {"w": workspace_id, "k": idempotency_key},
                )
                return {
                    "applied": False,
                    "duplicate": True,
                    "delta": int(existing["delta"]) if existing else -int(credits),
                    "balance": self._balance_in(conn, workspace_id),
                }
            if available < credits:
                # Nothing was written: the insert and the check are one transaction, so
                # a concurrent spend cannot slip between them.
                raise InsufficientCredits(available, credits)
            balance = self._balance_in(conn, workspace_id)
        return {"applied": True, "duplicate": False, "delta": -int(credits), "balance": balance}

    @staticmethod
    def _balance_in(conn, workspace_id: str) -> int:
        row = fetch_one(
            conn,
            "SELECT COALESCE(SUM(delta), 0) AS total FROM credit_entry WHERE workspace_id = :w",
            {"w": workspace_id},
        )
        return int(row["total"] if row is not None else 0)
