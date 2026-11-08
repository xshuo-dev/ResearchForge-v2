"""Publishing quotas and abuse reports (P6-15).

Two separate limits, because they protect different things:

* a per-publisher submission cap keeps one account from flooding the review queue,
* a per-workspace report cap keeps one workspace from flooding the operator's inbox.

Neither of these is a security control against a determined attacker; they are rate
limits that make the queue readable, and the code says so instead of implying more.
"""

from __future__ import annotations

import json

from ..cloud.store import Database, execute, fetch_all, fetch_one, new_id

MAX_OPEN_SUBMISSIONS = 5
MAX_OPEN_REPORTS = 20
RATE_LIMITS = {
    "submission": (10, 60),
    "report": (30, 60),
    "privacy-delete": (3, 24 * 60),
}
REPORT_REASONS = frozenset({"malware", "licence", "impersonation", "spam", "other"})


class AbuseError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class AbuseGuard:
    def __init__(self, db: Database):
        self.db = db

    def guard(self, *, action: str, subject: str, detail: dict | None = None) -> dict:
        """Sliding-window rate limit that also writes an audit row for every call.

        The row is inserted before the refusal is raised: raising inside the
        transaction would roll the evidence back (the same defect the login
        attempt counter had).
        """

        limit, window_minutes = RATE_LIMITS[action]
        with self.db.begin() as conn:
            row = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM abuse_signal "
                "WHERE action = :a AND subject = :s "
                "AND created_at > now() - make_interval(mins => :m)",
                {"a": action, "s": subject, "m": window_minutes},
            )
            used = int(row["n"])
            blocked = used >= limit
            execute(
                conn,
                "INSERT INTO abuse_signal (id, action, subject, outcome, limit_per_window, detail) "
                "VALUES (:i, :a, :s, :o, :l, CAST(:d AS jsonb))",
                {
                    "i": new_id(),
                    "a": action,
                    "s": subject,
                    "o": "blocked" if blocked else "counted",
                    "l": limit,
                    "d": json.dumps(detail or {}, sort_keys=True),
                },
            )
        if blocked:
            raise AbuseError(
                f"too many {action} actions in {window_minutes} minutes (limit {limit})",
                status=429,
            )
        return {"allowed": True, "used": used + 1, "limit": limit, "windowMinutes": window_minutes}

    def signals(self, *, limit: int = 100, action: str | None = None) -> list[dict]:
        statement = (
            "SELECT id, action, subject, outcome, limit_per_window, detail, created_at "
            "FROM abuse_signal"
        )
        params: dict = {"l": max(1, min(500, limit))}
        if action is not None:
            statement += " WHERE action = :a"
            params["a"] = action
        statement += " ORDER BY created_at DESC LIMIT :l"
        with self.db.read() as conn:
            rows = fetch_all(conn, statement, params)
        return [
            {
                "signalId": str(row["id"]),
                "action": str(row["action"]),
                "subject": str(row["subject"]),
                "outcome": str(row["outcome"]),
                "limitPerWindow": int(row["limit_per_window"]),
                "detail": row["detail"] or {},
                "at": row["created_at"].isoformat(),
            }
            for row in rows
        ]

    def check_submission_quota(self, *, publisher_id: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM package_version v "
                "JOIN market_package p ON p.id = v.package_id "
                "WHERE p.publisher_id = :p AND v.state = 'in_review'",
                {"p": publisher_id},
            )
        open_count = int(row["n"])
        allowed = open_count < MAX_OPEN_SUBMISSIONS
        return {
            "allowed": allowed,
            "openSubmissions": open_count,
            "limit": MAX_OPEN_SUBMISSIONS,
            "reason": None if allowed else f"{MAX_OPEN_SUBMISSIONS} submissions are already waiting for review",
        }

    def report(self, *, workspace_id: str, extension_id: str, reason: str, detail: str = "") -> dict:
        if reason not in REPORT_REASONS:
            raise AbuseError(f"unknown report reason {reason!r}")
        with self.db.begin() as conn:
            open_row = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM abuse_report WHERE workspace_id = :w AND state = 'open'",
                {"w": workspace_id},
            )
            if int(open_row["n"]) >= MAX_OPEN_REPORTS:
                raise AbuseError("too many open reports from this workspace; wait for triage", status=429)
            package = fetch_one(
                conn,
                "SELECT id FROM market_package WHERE extension_id = :e",
                {"e": extension_id},
            )
            identifier = new_id()
            execute(
                conn,
                "INSERT INTO abuse_report (id, workspace_id, package_id, reason, detail) "
                "VALUES (:i, :w, :p, :r, :d)",
                {
                    "i": identifier,
                    "w": workspace_id,
                    "p": None if package is None else package["id"],
                    "r": reason,
                    "d": detail[:1000],
                },
            )
        return {
            "reportId": identifier,
            "state": "open",
            "extensionId": extension_id,
            "reason": reason,
            "packageKnown": package is not None,
        }

    def list_open(self, *, limit: int = 100) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT r.*, p.extension_id FROM abuse_report r "
                "LEFT JOIN market_package p ON p.id = r.package_id "
                "WHERE r.state = 'open' ORDER BY r.created_at LIMIT :l",
                {"l": max(1, min(200, limit))},
            )
        return [
            {
                "reportId": str(row["id"]),
                "workspaceId": str(row["workspace_id"]),
                "extensionId": None if row["extension_id"] is None else str(row["extension_id"]),
                "reason": str(row["reason"]),
                "detail": str(row["detail"]),
                "at": row["created_at"].isoformat(),
            }
            for row in rows
        ]

    def triage(self, *, report_id: str, dismiss: bool) -> dict:
        with self.db.begin() as conn:
            row = fetch_one(conn, "SELECT state FROM abuse_report WHERE id = :i FOR UPDATE", {"i": report_id})
            if row is None:
                raise AbuseError(f"report {report_id!r} does not exist", status=404)
            if str(row["state"]) != "open":
                raise AbuseError(f"report is already {row['state']}", status=409)
            state = "dismissed" if dismiss else "reviewed"
            execute(
                conn,
                "UPDATE abuse_report SET state = :s, triaged_at = now() WHERE id = :i",
                {"i": report_id, "s": state},
            )
        return {"reportId": report_id, "state": state}
