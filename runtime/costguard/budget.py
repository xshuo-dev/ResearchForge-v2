"""P0 cost protection: persistent, restart-proof budget and circuit breaker.

The budget is enforced at the model-request boundary, not by a dashboard. Every
reserve, settle and release is one ``BEGIN IMMEDIATE`` transaction over the
store's *current-thread* write connection, so concurrent agents cannot overspend
the same daily pot and a sidecar restart cannot reset the spend or reopen a
tripped circuit.

Money is the primary unit, but a model without a verified price cannot be priced
in money. In that case the guard runs in ``tokens`` mode: it gates on a
token-equivalent ceiling and never invents a cost. An estimate therefore always
carries its mode, so an audit can tell a real money cost from a token-equivalent
allowance.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .pricing import CostEstimate

CLOSED = "CLOSED"
WARNING = "WARNING"
OPEN = "OPEN"

#: Daily budget, in CNY, when the operator has not configured one.
DEFAULT_DAILY_BUDGET_CNY = 5.0
#: Per-task budget, in CNY, when the operator has not configured one.
DEFAULT_TASK_BUDGET_CNY = 1.0
#: Token-equivalent ceilings used when prices are not verified. They keep a run
#: bounded without pretending to know the price.
DEFAULT_DAILY_TOKEN_CAP = 2_000_000
DEFAULT_TASK_TOKEN_CAP = 400_000

WARN_RATIO = 0.8

MODE_MONEY = "money"
MODE_TOKENS = "tokens"

DAILY_BUDGET_KEY = "costguard.daily_budget_cny"
TASK_BUDGET_KEY = "costguard.task_budget_cny"
DAILY_TOKEN_KEY = "costguard.daily_token_cap"
TASK_TOKEN_KEY = "costguard.task_token_cap"


class BudgetExceeded(RuntimeError):
    """A request was refused because a budget or the circuit breaker blocked it."""


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def current_day(clock: Any = time.time) -> str:
    """The local billing day (a date, so a run never splits across two days)."""
    return datetime.fromtimestamp(clock()).strftime("%Y-%m-%d")


def _as_float(value: Any, default: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if out > 0 else default


def _as_int(value: Any, default: int) -> int:
    try:
        out = int(float(value))
    except (TypeError, ValueError):
        return default
    return out if out > 0 else default


@dataclass
class BudgetDecision:
    """Outcome of one reserve attempt."""

    allowed: bool
    request_id: str
    trace_id: str
    reason: str = ""
    mode: str = MODE_MONEY
    daily_used: float = 0.0
    daily_limit: float = 0.0
    task_used: float = 0.0
    task_limit: float = 0.0
    circuit_state: str = CLOSED


@dataclass
class CostGuard:
    """Daily + per-task budget and circuit breaker, backed by the store.

    The guard owns a process-local lock and one write transaction per operation,
    taken over the store's *current-thread* connection. Because the store hands
    out one connection per thread, a worker thread that calls
    ``reserve``/``settle`` uses its own connection: the lock makes the
    read-check-write sequence atomic within the process, and ``BEGIN IMMEDIATE``
    makes it safe against other processes.
    """

    store: Any
    daily_budget_cny: float = DEFAULT_DAILY_BUDGET_CNY
    task_budget_cny: float = DEFAULT_TASK_BUDGET_CNY
    daily_token_cap: int = DEFAULT_DAILY_TOKEN_CAP
    task_token_cap: int = DEFAULT_TASK_TOKEN_CAP
    clock: Any = time.time
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _reservations: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.daily_budget_cny = _as_float(
            self.store.get_setting(DAILY_BUDGET_KEY, ""), self.daily_budget_cny
        )
        self.task_budget_cny = _as_float(
            self.store.get_setting(TASK_BUDGET_KEY, ""), self.task_budget_cny
        )
        self.daily_token_cap = _as_int(
            self.store.get_setting(DAILY_TOKEN_KEY, ""), self.daily_token_cap
        )
        self.task_token_cap = _as_int(
            self.store.get_setting(TASK_TOKEN_KEY, ""), self.task_token_cap
        )

    # ------------------------------------------------------------------ config
    def set_daily_budget(self, amount_cny: float) -> float:
        value = float(amount_cny)
        if value <= 0:
            raise ValueError("daily budget must be positive")
        self.store.set_setting(DAILY_BUDGET_KEY, str(value))
        with self._lock:
            self.daily_budget_cny = value
        return value

    def set_task_budget(self, amount_cny: float) -> float:
        value = float(amount_cny)
        if value <= 0:
            raise ValueError("task budget must be positive")
        self.store.set_setting(TASK_BUDGET_KEY, str(value))
        with self._lock:
            self.task_budget_cny = value
        return value

    def set_daily_token_cap(self, tokens: int) -> int:
        value = int(tokens)
        if value <= 0:
            raise ValueError("daily token cap must be positive")
        self.store.set_setting(DAILY_TOKEN_KEY, str(value))
        with self._lock:
            self.daily_token_cap = value
        return value

    def set_task_token_cap(self, tokens: int) -> int:
        value = int(tokens)
        if value <= 0:
            raise ValueError("task token cap must be positive")
        self.store.set_setting(TASK_TOKEN_KEY, str(value))
        with self._lock:
            self.task_token_cap = value
        return value

    # ------------------------------------------------------------------ state
    def snapshot(self, day: str | None = None) -> dict[str, Any]:
        day = day or current_day(self.clock)
        with self._lock:
            row = self.store.get_budget_state(day)
            used_cny = float(row["daily_spent_cny"])
            used_tokens = int(row["daily_spent_tokens"])
            ratio = (used_cny / self.daily_budget_cny) if self.daily_budget_cny > 0 else 0.0
            return {
                "day": day,
                "mode": self.mode_hint(),
                "dailyBudgetCny": self.daily_budget_cny,
                "dailySpentCny": round(used_cny, 6),
                "dailySpentTokens": used_tokens,
                "dailyTokenCap": self.daily_token_cap,
                "ratio": round(ratio, 6),
                "taskBudgetCny": self.task_budget_cny,
                "taskTokenCap": self.task_token_cap,
                "circuitState": row["circuit_state"],
                "warnedAt": row["warned_at"],
            }

    def mode_hint(self) -> str:
        """Best-effort mode label for reporting only.

        The per-request mode is decided by the estimate; this is just a hint so a
        status call is not silently labelled "money" when nothing is priced.
        """
        return MODE_TOKENS if self.store.list_model_pricing() and not any(
            p.get("input_price_per_1k") or p.get("output_price_per_1k")
            for p in self.store.list_model_pricing()
        ) else MODE_MONEY

    # -------------------------------------------------------- circuit breaker
    def _update_circuit(self, conn: Any, day: str, spent_cny: float, spent_tokens: int) -> str:
        """Move the persisted circuit state, warning at 80% and opening at 100%.

        State only ever moves forward while spending: a WARNING or OPEN persisted
        by a previous process is not silently reopened by this one. Runs inside
        the caller's ``BEGIN IMMEDIATE`` transaction on ``conn``.
        """
        row = conn.execute("SELECT * FROM budget_state WHERE day = ?", (day,)).fetchone()
        # In tokens mode no CNY pricing exists, so the money ratio is always 0
        # and would never open the circuit. Fall back to the token ratio against
        # the daily token cap so the breaker still trips in tokens mode.
        if self.daily_budget_cny > 0:
            ratio = spent_cny / self.daily_budget_cny
        elif self.daily_token_cap > 0:
            ratio = spent_tokens / self.daily_token_cap
        else:
            ratio = 0.0
        current = str((dict(row)["circuit_state"] if row else "") or CLOSED)

        if ratio >= 1.0:
            state = OPEN
        elif ratio >= WARN_RATIO:
            state = WARNING if current == CLOSED else current
        else:
            state = current if current in (WARNING, OPEN) else CLOSED

        warned_at = dict(row)["warned_at"] if row else None
        if (state == WARNING and not warned_at) or state == OPEN:
            warned_at = _now_iso()

        conn.execute(
            "INSERT INTO budget_state (day, daily_spent_cny, daily_spent_tokens, "
            "circuit_state, warned_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(day) DO UPDATE SET daily_spent_cny = excluded.daily_spent_cny, "
            "daily_spent_tokens = excluded.daily_spent_tokens, "
            "circuit_state = excluded.circuit_state, warned_at = excluded.warned_at, "
            "updated_at = excluded.updated_at",
            (day, float(spent_cny), int(spent_tokens), state, warned_at, _now_iso()),
        )
        return state

    def reset(self, day: str | None = None) -> dict[str, Any]:
        """Clear the day's spend and reopen the circuit (operator action)."""
        day = day or current_day(self.clock)
        with self._lock:
            conn = self.store.conn
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                self._ledger(conn, day, "daily", "", "reset", "reset", 0.0, 0, "operator reset")
                self._update_circuit(conn, day, 0.0, 0)
            self._reservations.clear()
        return self.snapshot(day)

    # ------------------------------------------------------------- ledger
    @staticmethod
    def _ledger(conn: Any, day: str, scope: str, task_id: str, ref_id: str,
                action: str, amount_cny: float, tokens: int,
                note: str | None = None) -> int:
        cur = conn.execute(
            "INSERT INTO budget_ledger (at, day, scope, task_id, ref_id, action, "
            "amount_cny, tokens, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_now_iso(), day, scope, task_id, ref_id, action,
             float(amount_cny), int(tokens), note),
        )
        return int(cur.lastrowid or 0)

    # ------------------------------------------------------------ reservations
    def reserve(self, *, task_id: str = "", dag_id: str = "", model: str = "",
                est: CostEstimate | None = None) -> BudgetDecision:
        """Atomically check both budgets and, if room, place a reservation.

        Reserving does not spend. The caller settles with :meth:`settle` (actual
        cost) or releases the unspent part with :meth:`release`. A refusal is
        recorded as a ledger ``refused`` row so the reason survives a restart.
        """
        request_id = uuid.uuid4().hex
        trace_id = uuid.uuid4().hex
        day = current_day(self.clock)

        with self._lock:
            conn = self.store.conn
            with conn:
                conn.execute("BEGIN IMMEDIATE")

                state = self.store.get_budget_state(day)
                circuit = str(state["circuit_state"] or CLOSED)
                daily_used_cny = float(state["daily_spent_cny"])
                daily_used_tokens = int(state["daily_spent_tokens"])

                if circuit == OPEN:
                    self._ledger(conn, day, "daily", task_id, request_id, "refused",
                                 0.0, 0, "circuit open")
                    return BudgetDecision(False, request_id, trace_id, reason="circuit_open",
                                          circuit_state=circuit,
                                          daily_used=daily_used_cny, daily_limit=self.daily_budget_cny)

                mode = est.mode if (est is not None) else MODE_MONEY
                task_used = self._task_spend(conn, day, task_id)

                # Outstanding reservations are committed but not yet settled spend.
                # Without counting them, N concurrent requests each see "room in the
                # pot", every one is allowed, and the daily budget is blown. The
                # ledger is authoritative across processes and restarts; the
                # in-process map only holds this process's live reservations.
                outstanding_daily = self._outstanding(conn, day, "daily", "")
                outstanding_task = self._outstanding(conn, day, "task", task_id)
                if mode == MODE_TOKENS:
                    daily_limit = self.daily_token_cap
                    task_limit = self.task_token_cap
                    request_amount = int(est.input_tokens + est.output_tokens) if est else 0
                else:
                    daily_limit = self.daily_budget_cny
                    task_limit = self.task_budget_cny
                    request_amount = float(est.amount_cny or 0.0) if est else 0.0

                if task_id and task_used + outstanding_task + request_amount > task_limit + 1e-9:
                    self._ledger(conn, day, "task", task_id, request_id, "refused",
                                 float(request_amount), int(request_amount),
                                 "task budget exceeded")
                    return BudgetDecision(False, request_id, trace_id, mode=mode,
                                          reason="task_budget_exceeded", circuit_state=circuit,
                                          daily_used=daily_used_cny, daily_limit=daily_limit,
                                          task_used=task_used, task_limit=task_limit)

                if daily_used_cny + outstanding_daily + request_amount > daily_limit + 1e-9:
                    self._ledger(conn, day, "daily", task_id, request_id, "refused",
                                 float(request_amount), int(request_amount),
                                 "daily budget exceeded")
                    state = self._update_circuit(conn, day, daily_used_cny, daily_used_tokens)
                    return BudgetDecision(False, request_id, trace_id, mode=mode,
                                          reason="daily_budget_exceeded", circuit_state=state,
                                          daily_used=daily_used_cny, daily_limit=daily_limit,
                                          task_used=task_used, task_limit=task_limit)

                self._reservations[request_id] = {
                    "request_id": request_id, "task_id": task_id, "mode": mode,
                    "amount": request_amount,
                }
                scope = "task" if task_id else "daily"
                self._ledger(conn, day, scope, task_id, request_id, "reserve",
                             float(request_amount), int(request_amount), None)
                return BudgetDecision(True, request_id, trace_id, mode=mode, circuit_state=circuit,
                                      daily_used=daily_used_cny, daily_limit=daily_limit,
                                      task_used=task_used, task_limit=task_limit)

    def _task_spend(self, conn: Any, day: str, task_id: str) -> float:
        """Net charged spend for a task: settled minus released.

        Counting only ``settle`` rows ignored ``release`` rows, so a released
        reservation still looked spent. ``SUM`` is NULL when no row matches.
        """
        if not task_id:
            return 0.0
        row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN action = 'settle' THEN amount_cny ELSE -amount_cny END), 0.0) AS spent"
            " FROM budget_ledger WHERE day = ? AND task_id = ? AND action IN ('settle', 'release')",
            (day, task_id),
        ).fetchone()
        return float(row["spent"] if row else 0.0)

    def _outstanding(self, conn: Any, day: str, scope: str, task_id: str) -> float:
        """Reservations committed but not yet settled or released.

        ``reserve`` rows are money/tokens held by an in-flight request:
        ``settle`` converts one into actual spend and ``release`` returns it.
        The in-process ``_reservations`` map only covers this process's live
        requests; after a restart it is empty, so the ledger is the only
        authority that keeps concurrent reservations from blowing the budget.
        """
        row = conn.execute(
            "SELECT COALESCE(SUM(amount_cny), 0.0) AS outstanding FROM budget_ledger "
            "WHERE day = ? AND scope = ? AND task_id = ? AND action = 'reserve' "
            "AND ref_id NOT IN (SELECT ref_id FROM budget_ledger "
            "  WHERE day = ? AND action IN ('settle', 'release'))",
            (day, scope, task_id or "", day),
        ).fetchone()
        return float(row["outstanding"] if row else 0.0)

    def settle(self, request_id: str, *, task_id: str = "", model: str = "",
               est: CostEstimate | None = None) -> float:
        """Charge a reservation's actual cost and refresh the circuit state."""
        day = current_day(self.clock)
        with self._lock:
            reservation = self._reservations.pop(request_id, None)
            if reservation is None:
                raise BudgetExceeded(f"unknown reservation {request_id}")

            mode = reservation.get("mode", MODE_MONEY)
            # The amount charged is money in money mode, tokens in tokens mode.
            # ``daily_spent_tokens`` always accumulates the real token volume, so
            # the reporting counter is meaningful in either mode.
            spent_tokens = int(est.input_tokens + est.output_tokens) if est else 0
            if mode == MODE_TOKENS:
                amount = spent_tokens
                amount_cny = 0.0
            else:
                amount_cny = float(est.amount_cny or 0.0) if est else 0.0
                amount = amount_cny

            conn = self.store.conn
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                state = self.store.get_budget_state(day)
                daily_used_cny = float(state["daily_spent_cny"]) + amount_cny
                daily_used_tokens = int(state["daily_spent_tokens"]) + spent_tokens
                scope = "task" if task_id else "daily"
                self._ledger(conn, day, scope, task_id, request_id, "settle",
                             amount_cny, int(amount), None)
                self._update_circuit(conn, day, daily_used_cny, daily_used_tokens)
            return amount

    def release(self, request_id: str, *, task_id: str = "", reason: str = "unused") -> float:
        """Return an unspent reservation so a task never holds budget it did not use."""
        day = current_day(self.clock)
        with self._lock:
            reservation = self._reservations.pop(request_id, None)
            if reservation is None:
                return 0.0
            amount = float(reservation.get("amount") or 0.0)
            conn = self.store.conn
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                self._ledger(conn, day, "task" if task_id else "daily", task_id,
                             request_id, "release", -amount, 0, reason)
            return amount

    def release_task(self, task_id: str, reason: str = "task ended") -> float:
        """Release every outstanding reservation owned by one task.

        Called when a task reaches a terminal state, so budget the task reserved
        but never spent is returned to the daily pot instead of being stranded.
        """
        total = 0.0
        owned = [rid for rid, res in self._reservations.items() if res.get("task_id") == task_id]
        for request_id in owned:
            total += self.release(request_id, task_id=task_id, reason=reason)
        return total


__all__ = [
    "BudgetExceeded", "BudgetDecision", "CLOSED", "OPEN", "WARNING", "WARN_RATIO",
    "DEFAULT_DAILY_BUDGET_CNY", "DEFAULT_TASK_BUDGET_CNY", "DEFAULT_DAILY_TOKEN_CAP",
    "DEFAULT_TASK_TOKEN_CAP", "MODE_MONEY", "MODE_TOKENS",
    "DAILY_BUDGET_KEY", "TASK_BUDGET_KEY", "DAILY_TOKEN_KEY", "TASK_TOKEN_KEY",
    "CostGuard", "current_day",
]
