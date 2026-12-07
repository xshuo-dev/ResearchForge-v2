"""Model gateway: rate limiting, BYOK storage, usage accounting and budget enforcement.

Nothing here talks to a provider. The gateway is the *accounting and policy* boundary:
a request is admitted (or refused) with a reservation, then settled with the real
token counts from the provider receipt. That ordering is what makes
"budget exceeded blocks new requests" testable without spending money.
"""

from __future__ import annotations

import datetime
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional

from .keys import KeyRing
from .security import Sealer
from .store import Database, execute, fetch_one, new_id
from .tenants import TenantPolicy


class GatewayError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class RateLimited(GatewayError):
    def __init__(self, message: str = "rate limit exceeded", retry_after: int = 60):
        super().__init__(message, status=429)
        self.retry_after = retry_after


class BudgetExceeded(GatewayError):
    def __init__(self, message: str = "monthly budget exhausted"):
        super().__init__(message, status=402)


class ModelNotFound(GatewayError):
    def __init__(self, model: str):
        super().__init__(f"model {model!r} is not served by this gateway", status=404)


@dataclass
class TokenBucket:
    """Simple per-key token bucket; process-local by design (documented limit)."""

    capacity: int
    refill_per_second: float
    tokens: float = field(default=0.0)
    updated: float = field(default_factory=time.monotonic)

    def take(self, amount: float = 1.0, *, now: float | None = None) -> tuple[bool, float]:
        moment = time.monotonic() if now is None else now
        elapsed = max(0.0, moment - self.updated)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_second)
        self.updated = moment
        if self.tokens >= amount:
            self.tokens -= amount
            return True, 0.0
        missing = amount - self.tokens
        wait = missing / self.refill_per_second if self.refill_per_second else 60.0
        return False, wait


# price per 1M tokens in micro-USD (1e-6 USD); None means "unknown, do not invent a cost"
PRICE_TABLE: Dict[str, dict] = {
    "deepseek-flash": {"prompt": None, "completion": None},
    "deepseek-chat": {"prompt": None, "completion": None},
}

# Model aliasing so a client version bump cannot silently change the billed model.
MODEL_MAP = {
    "deepseek-flash": "deepseek-flash",
    "deepseek-v4.1-flash": "deepseek-flash",
    "deepseek-chat": "deepseek-chat",
}


class ModelGateway:
    def __init__(
        self,
        db: Database,
        *,
        tenants: TenantPolicy,
        sealer: Sealer,
        keys: "KeyRing | None" = None,
        rate_limit_per_minute: int = 120,
    ):
        self.db = db
        self.tenants = tenants
        self.sealer = sealer
        self.keys = keys or KeyRing([sealer.key])
        self.rate_limit_per_minute = rate_limit_per_minute
        self._buckets: Dict[str, TokenBucket] = {}
        self._lock = threading.Lock()

    # -- rate limiting ---------------------------------------------------
    def check_rate(self, key: str) -> None:
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = TokenBucket(
                    capacity=max(1, self.rate_limit_per_minute),
                    refill_per_second=max(0.001, self.rate_limit_per_minute / 60.0),
                )
                bucket.tokens = float(bucket.capacity)
                self._buckets[key] = bucket
            allowed, wait = bucket.take()
        if not allowed:
            raise RateLimited(retry_after=int(wait) + 1)

    # -- BYOK ------------------------------------------------------------
    def store_key(self, *, user_id: str, provider: str, api_key: str) -> dict:
        if not api_key or len(api_key) < 8:
            raise GatewayError("api key looks too short", status=400)
        sealed = self.keys.seal(api_key)
        with self.db.begin() as conn:
            execute(
                conn,
                "INSERT INTO byok_key (user_id, provider, ciphertext, updated_at) VALUES (:u, :p, :c, now()) "
                "ON CONFLICT (user_id) DO UPDATE SET provider = EXCLUDED.provider, "
                "ciphertext = EXCLUDED.ciphertext, updated_at = now()",
                {"u": user_id, "p": provider[:40], "c": sealed},
            )
        return {"provider": provider[:40], "stored": True, "length": len(api_key)}

    def key_hint(self, *, user_id: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(
                conn, "SELECT provider, ciphertext FROM byok_key WHERE user_id = :u", {"u": user_id}
            )
        if row is None:
            return {"provider": None, "present": False}
        plain = self.keys.open(row["ciphertext"])
        return {
            "provider": row["provider"],
            "present": True,
            "prefix": plain[:4] + "…",
            "length": len(plain),
        }

    # -- budget ----------------------------------------------------------
    def set_budget(self, *, workspace_id: str, monthly_micro_usd: int) -> dict:
        if monthly_micro_usd < 0:
            raise GatewayError("budget must not be negative")
        with self.db.begin() as conn:
            execute(
                conn,
                "INSERT INTO budget (workspace_id, monthly_micro_usd, reserved_micro_usd, updated_at) "
                "VALUES (:w, :m, 0, now()) ON CONFLICT (workspace_id) DO UPDATE SET "
                "monthly_micro_usd = EXCLUDED.monthly_micro_usd, updated_at = now()",
                {"w": workspace_id, "m": int(monthly_micro_usd)},
            )
        return self.budget_status(workspace_id=workspace_id)

    def budget_status(self, *, workspace_id: str) -> dict:
        with self.db.read() as conn:
            budget = fetch_one(
                conn, "SELECT monthly_micro_usd, reserved_micro_usd FROM budget WHERE workspace_id = :w",
                {"w": workspace_id},
            )
            used = fetch_one(
                conn,
                "SELECT coalesce(sum(cost_micro_usd), 0) AS spent, count(*) AS requests "
                "FROM model_usage WHERE workspace_id = :w",
                {"w": workspace_id},
            )
        monthly = 0 if budget is None else int(budget["monthly_micro_usd"])
        reserved = 0 if budget is None else int(budget["reserved_micro_usd"])
        spent = int(used["spent"] or 0)
        return {
            "workspaceId": workspace_id,
            "monthlyMicroUsd": monthly,
            "reservedMicroUsd": reserved,
            "spentMicroUsd": spent,
            "remainingMicroUsd": monthly - spent - reserved,
            "requests": int(used["requests"] or 0),
            "exhausted": monthly > 0 and (spent + reserved) >= monthly,
        }

    def reserve(self, *, workspace_id: str, estimated_micro_usd: int) -> dict:
        if estimated_micro_usd < 0:
            raise GatewayError("reservation must not be negative")
        with self.db.begin() as conn:
            conn.execute(
                _text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"budget:{workspace_id}"}
            )
            row = fetch_one(
                conn,
                "SELECT monthly_micro_usd, reserved_micro_usd FROM budget WHERE workspace_id = :w",
                {"w": workspace_id},
            )
            spent = fetch_one(
                conn,
                "SELECT coalesce(sum(cost_micro_usd), 0) AS s FROM model_usage WHERE workspace_id = :w",
                {"w": workspace_id},
            )
            monthly = 0 if row is None else int(row["monthly_micro_usd"])
            reserved = 0 if row is None else int(row["reserved_micro_usd"])
            spent_total = int(spent["s"] or 0)
            if monthly > 0 and spent_total + reserved + estimated_micro_usd > monthly:
                raise BudgetExceeded(
                    f"budget would be exceeded: spent {spent_total} + reserved {reserved} + "
                    f"estimate {estimated_micro_usd} > monthly {monthly}"
                )
            execute(
                conn,
                "INSERT INTO budget (workspace_id, monthly_micro_usd, reserved_micro_usd, updated_at) "
                "VALUES (:w, :m, :r, now()) ON CONFLICT (workspace_id) DO UPDATE SET "
                "reserved_micro_usd = EXCLUDED.reserved_micro_usd, updated_at = now()",
                {"w": workspace_id, "m": monthly, "r": reserved + estimated_micro_usd},
            )
        return {"reservedMicroUsd": estimated_micro_usd}

    # -- admission + settlement -----------------------------------------
    def admit(
        self,
        *,
        user_id: str,
        workspace_id: str,
        model: str,
        request_id: str,
        estimate_micro_usd: int = 0,
    ) -> dict:
        self.tenants.require_workspace(user_id, workspace_id)
        self.check_rate(f"user:{user_id}")
        canonical = MODEL_MAP.get(model)
        if canonical is None:
            raise ModelNotFound(model)
        self.reserve(workspace_id=workspace_id, estimated_micro_usd=estimate_micro_usd)
        return {
            "requestId": request_id,
            "model": canonical,
            "reservedMicroUsd": estimate_micro_usd,
            "pricing": PRICE_TABLE.get(canonical, {"prompt": None, "completion": None}),
        }

    def settle(
        self,
        *,
        user_id: str,
        workspace_id: str,
        model: str,
        request_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_micro_usd: Optional[int] = None,
        released_reservation_micro_usd: int = 0,
    ) -> dict:
        """Record the real usage; `cost_micro_usd=None` keeps the cost unknown."""

        canonical = MODEL_MAP.get(model, model)
        if prompt_tokens < 0 or completion_tokens < 0:
            raise GatewayError("token counts must not be negative")
        # Tenant isolation: settle must not accept a workspace the caller is not
        # a member of (admit checks this too; settle must not be the odd one out).
        self.tenants.require_workspace(user_id, workspace_id)
        with self.db.begin() as conn:
            existing = fetch_one(
                conn, "SELECT id FROM model_usage WHERE request_id = :r", {"r": request_id}
            )
            if existing is not None:
                raise GatewayError("request_id was already settled", status=409)
            # Guard against settling a request_id that belongs to another
            # workspace: cross-workspace usage records would corrupt budgets.
            admitted = fetch_one(
                conn,
                "SELECT id FROM model_usage WHERE request_id = :r AND workspace_id = :w",
                {"r": request_id, "w": workspace_id},
            )
            prior = fetch_one(
                conn,
                "SELECT id FROM usage_hold WHERE request_id = :r AND workspace_id = :w",
                {"r": request_id, "w": workspace_id},
            )
            # If the request_id exists but under a different workspace, refuse
            # rather than double-counting another tenant's request.
            if admitted is None and prior is None:
                other = fetch_one(
                    conn,
                    "SELECT workspace_id FROM model_usage WHERE request_id = :r "
                    "UNION SELECT workspace_id FROM usage_hold WHERE request_id = :r",
                    {"r": request_id},
                )
                if other is not None:
                    raise GatewayError("request_id belongs to another workspace", status=403)
            execute(
                conn,
                "INSERT INTO model_usage (workspace_id, user_id, model, request_id, prompt_tokens, "
                "completion_tokens, cost_micro_usd) VALUES (:w, :u, :m, :r, :p, :c, :cost)",
                {
                    "w": workspace_id,
                    "u": user_id,
                    "m": canonical,
                    "r": request_id,
                    "p": int(prompt_tokens),
                    "c": int(completion_tokens),
                    "cost": None if cost_micro_usd is None else int(cost_micro_usd),
                },
            )
            if released_reservation_micro_usd:
                row = fetch_one(
                    conn,
                    "SELECT reserved_micro_usd FROM budget WHERE workspace_id = :w",
                    {"w": workspace_id},
                )
                if row is not None:
                    new_value = max(0, int(row["reserved_micro_usd"]) - int(released_reservation_micro_usd))
                    execute(
                        conn,
                        "UPDATE budget SET reserved_micro_usd = :r, updated_at = now() WHERE workspace_id = :w",
                        {"r": new_value, "w": workspace_id},
                    )
        return {
            "requestId": request_id,
            "model": canonical,
            "promptTokens": int(prompt_tokens),
            "completionTokens": int(completion_tokens),
            "costMicroUsd": cost_micro_usd,
            "costKnown": cost_micro_usd is not None,
        }

    def usage(self, *, workspace_id: str, limit: int = 50) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                _text(
                    "SELECT request_id, model, prompt_tokens, completion_tokens, cost_micro_usd, created_at "
                    "FROM model_usage WHERE workspace_id = :w ORDER BY id DESC LIMIT :l"
                ),
                {"w": workspace_id, "l": max(1, min(limit, 500))},
            )
            return [
                {
                    "requestId": row._mapping["request_id"],
                    "model": row._mapping["model"],
                    "promptTokens": row._mapping["prompt_tokens"],
                    "completionTokens": row._mapping["completion_tokens"],
                    "costMicroUsd": row._mapping["cost_micro_usd"],
                    "at": row._mapping["created_at"].isoformat(),
                }
                for row in rows
            ]


def _text(sql: str):
    from sqlalchemy import text

    return text(sql)
