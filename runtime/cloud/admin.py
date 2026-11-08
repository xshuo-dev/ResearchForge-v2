"""Operator overview (P6-14).

This is a read-only summary so an operator can see whether anything needs attention.
It is deliberately *aggregate*: no emails, no device fingerprints, no payloads. Anything
an operator needs to act on is a separate endpoint with its own audit trail, so the
dashboard cannot be used to browse customer data.

Money numbers come from the sandbox provider, and every response says so instead of
presenting play money as revenue.
"""

from __future__ import annotations

from ..cloud.store import Database, fetch_all, fetch_one

ORDER_STATES = ("draft", "pending", "paid", "failed", "refunded", "cancelled")


class AdminConsole:
    def __init__(self, db: Database):
        self.db = db

    def overview(self) -> dict:
        with self.db.read() as conn:
            users = _scalar(conn, "SELECT COUNT(*) FROM app_user")
            workspaces = _scalar(conn, "SELECT COUNT(*) FROM workspace")
            memberships = _scalar(conn, "SELECT COUNT(*) FROM membership")
            devices = _scalar(conn, "SELECT COUNT(*) FROM device WHERE state = 'approved'")
            pending_reviews = _scalar(conn, "SELECT COUNT(*) FROM package_version WHERE state = 'in_review'")
            open_reports = _scalar(conn, "SELECT COUNT(*) FROM abuse_report WHERE state = 'open'")
            publishers = fetch_all(
                conn,
                "SELECT state, COUNT(*) AS n FROM publisher GROUP BY state ORDER BY state",
            )
            orders = fetch_all(
                conn,
                "SELECT state, COUNT(*) AS n, COALESCE(SUM(amount_cents), 0) AS cents "
                "FROM plan_order GROUP BY state",
            )
            credits = fetch_all(
                conn,
                "SELECT COALESCE(SUM(delta) FILTER (WHERE delta > 0), 0) AS granted, "
                "COALESCE(SUM(-delta) FILTER (WHERE delta < 0), 0) AS spent, "
                "COALESCE(SUM(delta), 0) AS balance FROM credit_entry",
            )
            subscriptions = fetch_all(
                conn,
                "SELECT s.plan_id, COUNT(*) AS n FROM subscription s "
                "WHERE s.state = 'active' GROUP BY s.plan_id ORDER BY s.plan_id",
            )
            worst_hold = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM usage_hold WHERE state = 'held'",
                {},
            )
        order_counts = {state: 0 for state in ORDER_STATES}
        revenue_by_state = {state: 0 for state in ORDER_STATES}
        for row in orders:
            order_counts[str(row["state"])] = int(row["n"])
            revenue_by_state[str(row["state"])] = int(row["cents"])
        finance = credits[0] if credits else {"granted": 0, "spent": 0, "balance": 0}
        return {
            "accounts": {"users": users, "workspaces": workspaces, "memberships": memberships, "approvedDevices": devices},
            "market": {
                "pendingReviews": pending_reviews,
                "openReports": open_reports,
                "publishersByState": {str(row["state"]): int(row["n"]) for row in publishers},
            },
            "billing": {
                "ordersByState": order_counts,
                "amountCentsByState": revenue_by_state,
                "activeSubscriptions": [
                    {"planId": str(row["plan_id"]), "workspaces": int(row["n"])} for row in subscriptions
                ],
                "credits": {
                    "granted": int(finance["granted"]),
                    "spent": int(finance["spent"]),
                    "balance": int(finance["balance"]),
                },
                "openHolds": int(worst_hold["n"]) if worst_hold else 0,
                "provider": "sandbox",
                "note": "amounts come from the sandbox provider: they are not revenue",
            },
            "redaction": "aggregate counts only; no emails, device fingerprints or payloads",
        }


def _scalar(conn, statement: str) -> int:
    row = fetch_one(conn, statement, {})
    return int(list(row.values())[0]) if row else 0
