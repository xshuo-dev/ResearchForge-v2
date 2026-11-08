"""Plan catalogue and upgrade/downgrade rules (P6-01).

A plan row is data; the limits live here so a caller can ask "may this workspace
run a third concurrent task" without reading the database. Downgrades never delete
anything: they take effect at the end of the paid period, and the caller is told
which limits will shrink.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Mapping

from ..cloud.store import Database, execute, fetch_all, fetch_one


class PlanError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    tier: int
    monthly_cents: int
    monthly_credits: int
    max_concurrent_tasks: int
    max_seats: int
    gpu_allowed: bool

    def describe(self) -> dict:
        return {
            "planId": self.id,
            "name": self.name,
            "tier": self.tier,
            "monthlyCents": self.monthly_cents,
            "monthlyCredits": self.monthly_credits,
            "maxConcurrentTasks": self.max_concurrent_tasks,
            "maxSeats": self.max_seats,
            "gpuAllowed": self.gpu_allowed,
        }


# The seeded plans. Tier ordering is the only thing upgrade logic trusts.
PLAN_LIMITS: Dict[str, Plan] = {
    "free": Plan(
        id="free",
        name="Free",
        tier=0,
        monthly_cents=0,
        monthly_credits=2_000,
        max_concurrent_tasks=1,
        max_seats=1,
        gpu_allowed=False,
    ),
    "pro": Plan(
        id="pro",
        name="Pro",
        tier=10,
        monthly_cents=3_900,
        monthly_credits=60_000,
        max_concurrent_tasks=2,
        max_seats=3,
        gpu_allowed=True,
    ),
    "team": Plan(
        id="team",
        name="Team",
        tier=20,
        monthly_cents=14_900,
        monthly_credits=300_000,
        max_concurrent_tasks=4,
        max_seats=20,
        gpu_allowed=True,
    ),
}


class PlanCatalog:
    def __init__(self, db: Database):
        self.db = db

    def seed(self) -> dict:
        """Insert the catalogue rows; never overwrite an operator's edit."""

        with self.db.begin() as conn:
            for plan in PLAN_LIMITS.values():
                execute(
                    conn,
                    "INSERT INTO plan (id, name, tier, monthly_cents, monthly_credits, "
                    "max_concurrent_tasks, max_seats, gpu_allowed) "
                    "VALUES (:id, :name, :tier, :cents, :credits, :tasks, :seats, :gpu) "
                    "ON CONFLICT (id) DO NOTHING",
                    {
                        "id": plan.id,
                        "name": plan.name,
                        "tier": plan.tier,
                        "cents": plan.monthly_cents,
                        "credits": plan.monthly_credits,
                        "tasks": plan.max_concurrent_tasks,
                        "seats": plan.max_seats,
                        "gpu": plan.gpu_allowed,
                    },
                )
        return {"plans": len(PLAN_LIMITS)}

    def get(self, plan_id: str) -> Plan:
        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT * FROM plan WHERE id = :p", {"p": plan_id})
        if row is None:
            raise PlanError(f"unknown plan {plan_id!r}", status=404)
        return _to_plan(row)

    def all(self) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(conn, "SELECT * FROM plan ORDER BY tier")
        return [_to_plan(row).describe() for row in rows]

    # -- subscription ---------------------------------------------------
    def expire_if_due(self, *, workspace_id: str) -> None:
        """Lazy expiry: an active subscription past its period end becomes past_due.

        Expiry is evaluated when someone asks about the workspace rather than by a
        scheduler, and the caller is told the period ended instead of silently
        keeping paid limits forever.
        """

        with self.db.begin() as conn:
            row = fetch_one(
                conn,
                "SELECT state, period_end FROM subscription WHERE workspace_id = :w FOR UPDATE",
                {"w": workspace_id},
            )
            if row is None or str(row["state"]) != "active":
                return
            if row["period_end"] > datetime.now(timezone.utc):
                return
            execute(
                conn,
                "UPDATE subscription SET state = 'past_due', updated_at = now() WHERE workspace_id = :w",
                {"w": workspace_id},
            )

    def current(self, *, workspace_id: str) -> dict:
        self.expire_if_due(workspace_id=workspace_id)
        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT * FROM subscription WHERE workspace_id = :w", {"w": workspace_id})
        if row is None:
            plan = self.get("free")
            return {"plan": plan.describe(), "state": "active", "seats": 0, "limits": _limits(plan)}
        state = str(row["state"])
        if state != "active":
            plan = self.get("free")
            return {
                "plan": plan.describe(),
                "state": state,
                "previousPlan": str(row["plan_id"]),
                "periodStart": row["period_start"].isoformat(),
                "periodEnd": row["period_end"].isoformat(),
                "creditsGranted": int(row["credits_granted"]),
                "limits": _limits(plan),
            }
        plan = self.get(str(row["plan_id"]))
        return {
            "plan": plan.describe(),
            "state": state,
            "periodStart": row["period_start"].isoformat(),
            "periodEnd": row["period_end"].isoformat(),
            "creditsGranted": int(row["credits_granted"]),
            "limits": _limits(plan),
        }

    def check_transition(self, current_id: str, target_id: str) -> dict:
        """Return the effect of moving between plans; refuse nonsense transitions."""

        current = self.get(current_id)
        target = self.get(target_id)
        if current.id == target.id:
            raise PlanError("workspace is already on this plan", status=409)
        direction = "upgrade" if target.tier > current.tier else "downgrade"
        shrinks = [
            key
            for key, before, after in (
                ("maxConcurrentTasks", current.max_concurrent_tasks, target.max_concurrent_tasks),
                ("maxSeats", current.max_seats, target.max_seats),
                ("monthlyCredits", current.monthly_credits, target.monthly_credits),
            )
            if after < before
        ]
        if direction == "downgrade" and current.monthly_cents == 0:
            raise PlanError("the free plan cannot be downgraded", status=409)
        return {
            "direction": direction,
            "from": current.describe(),
            "to": target.describe(),
            "effective": "immediately" if direction == "upgrade" else "at period end",
            "limitsThatShrink": shrinks,
            "dataDeleted": False,
        }

    def apply(self, *, workspace_id: str, plan_id: str, months: int = 1) -> dict:
        plan = self.get(plan_id)
        if months < 1 or months > 36:
            raise PlanError("months must be between 1 and 36")
        with self.db.begin() as conn:
            execute(
                conn,
                "INSERT INTO subscription (workspace_id, plan_id, state, period_start, period_end, "
                "credits_granted, updated_at) "
                "VALUES (:w, :p, 'active', now(), now() + make_interval(months => :m), :c, now()) "
                "ON CONFLICT (workspace_id) DO UPDATE SET plan_id = EXCLUDED.plan_id, state = 'active', "
                "period_start = now(), period_end = EXCLUDED.period_end, "
                "credits_granted = EXCLUDED.credits_granted, updated_at = now()",
                {"w": workspace_id, "p": plan.id, "m": months, "c": plan.monthly_credits},
            )
        return self.current(workspace_id=workspace_id)

    def may_run_task(self, *, workspace_id: str, running: int) -> dict:
        plan = self.get(self.current(workspace_id=workspace_id)["plan"]["planId"])
        allowed = running < plan.max_concurrent_tasks
        return {
            "allowed": allowed,
            "running": running,
            "limit": plan.max_concurrent_tasks,
            "reason": None if allowed else f"plan {plan.id} allows {plan.max_concurrent_tasks} concurrent task(s)",
        }


def _limits(plan: Plan) -> dict:
    return {
        "maxConcurrentTasks": plan.max_concurrent_tasks,
        "maxSeats": plan.max_seats,
        "monthlyCredits": plan.monthly_credits,
        "gpuAllowed": plan.gpu_allowed,
    }


def _to_plan(row: Mapping) -> Plan:
    return Plan(
        id=str(row["id"]),
        name=str(row["name"]),
        tier=int(row["tier"]),
        monthly_cents=int(row["monthly_cents"]),
        monthly_credits=int(row["monthly_credits"]),
        max_concurrent_tasks=int(row["max_concurrent_tasks"]),
        max_seats=int(row["max_seats"]),
        gpu_allowed=bool(row["gpu_allowed"]),
    )
