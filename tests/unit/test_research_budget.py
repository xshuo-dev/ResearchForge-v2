"""Direct tests for runtime.research.budget.ResourceBudget.

The budget is a hard gate, so every rule here is a contract the rest of the system
relies on: no slot over the limit, no token spend past the ceiling, wall-clock
expiry driven by an injectable clock rather than real time.
"""

from __future__ import annotations

import threading

import pytest

from runtime.research.budget import BudgetError, Limits, ResourceBudget


class FakeClock:
    """Monotonic clock the tests move by hand, so no test sleeps."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


def make(clock: FakeClock, **overrides) -> ResourceBudget:
    return ResourceBudget(limits=Limits(**{"max_tasks": 2, "max_minutes": 30.0, "max_tokens": 1000, **overrides}), _clock=clock)


# -- lifecycle -------------------------------------------------------------


def test_acquire_takes_a_slot_and_reports_it(clock: FakeClock):
    budget = make(clock)
    snapshot = budget.acquire("task-1")
    assert list(snapshot["running"]) == ["task-1"]


def test_acquire_refuses_when_every_slot_is_taken(clock: FakeClock):
    budget = make(clock, max_tasks=1)
    budget.acquire("task-1")
    with pytest.raises(BudgetError, match="no slot available"):
        budget.acquire("task-2")


def test_acquire_refuses_a_double_acquire(clock: FakeClock):
    budget = make(clock)
    budget.acquire("task-1")
    with pytest.raises(BudgetError, match="already holds a slot"):
        budget.acquire("task-1")


def test_release_frees_the_slot_for_someone_else(clock: FakeClock):
    budget = make(clock, max_tasks=1)
    budget.acquire("task-1")
    budget.release("task-1")
    snapshot = budget.acquire("task-2")
    assert list(snapshot["running"]) == ["task-2"]


def test_release_of_an_unknown_task_is_a_noop(clock: FakeClock):
    budget = make(clock)
    snapshot = budget.release("ghost")
    assert snapshot["running"] == {}


def test_release_all_returns_and_clears_every_slot(clock: FakeClock):
    budget = make(clock)
    budget.acquire("task-1")
    budget.acquire("task-2")
    released = budget.release_all(reason="shutdown")
    assert released == ["task-1", "task-2"]
    assert budget.snapshot()["running"] == {}


def test_release_all_on_an_empty_budget_returns_nothing(clock: FakeClock):
    assert make(clock).release_all() == []


# -- token accounting ------------------------------------------------------


def test_charge_accumulates_on_the_task_slot(clock: FakeClock):
    budget = make(clock)
    budget.acquire("task-1")
    budget.charge("task-1", 300)
    budget.charge("task-1", 200)
    assert budget.spent_tokens_locked() == 500


def test_charge_refuses_a_task_without_a_slot(clock: FakeClock):
    with pytest.raises(BudgetError, match="is not running"):
        make(clock).charge("ghost", 10)


def test_charge_refuses_negative_tokens(clock: FakeClock):
    budget = make(clock)
    budget.acquire("task-1")
    with pytest.raises(BudgetError, match="cannot be negative"):
        budget.charge("task-1", -1)


def test_charge_that_breaks_the_ceiling_raises(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    budget.acquire("task-1")
    with pytest.raises(BudgetError, match="token budget exceeded"):
        budget.charge("task-1", 101)
    # The spend is recorded before the refusal: the caller is expected to stop and
    # release, so the accounting must still reflect what was actually consumed.
    assert budget.spent_tokens_locked() == 101


def test_charge_over_the_ceiling_by_one_token_is_refused(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    budget.acquire("task-1")
    budget.charge("task-1", 99)
    with pytest.raises(BudgetError):
        budget.charge("task-1", 2)
    assert budget.spent_tokens_locked() == 101


def test_would_exceed_predicts_the_ceiling_without_charging(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    budget.acquire("task-1")
    budget.charge("task-1", 90)
    assert budget.would_exceed(10) is False
    assert budget.would_exceed(11) is True
    assert budget.spent_tokens_locked() == 90, "the check must not charge anything"


def test_charge_request_works_without_a_slot(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    snapshot = budget.charge_request("request-1", 60)
    assert snapshot["tokensSpent"] == 60
    assert budget.would_exceed(41) is True


def test_charge_request_that_breaks_the_ceiling_raises(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    budget.charge_request("request-1", 60)
    with pytest.raises(BudgetError, match="token budget exceeded"):
        budget.charge_request("request-2", 41)


def test_request_charges_share_the_ceiling_with_slot_charges(clock: FakeClock):
    budget = make(clock, max_tokens=100)
    budget.acquire("task-1")
    budget.charge("task-1", 50)
    budget.charge_request("request-1", 40)
    assert budget.would_exceed(11) is True
    assert budget.would_exceed(10) is False


# -- wall-clock expiry -----------------------------------------------------


def test_expired_tasks_stop_counting_toward_the_token_ceiling(clock: FakeClock):
    budget = make(clock, max_minutes=10.0)
    budget.acquire("task-1")
    budget.charge("task-1", 999)
    assert budget.spent_tokens_locked() == 999
    clock.advance(10 * 60 + 1)
    # The slot is past its wall-clock limit: expire it, then the ceiling is free.
    assert budget.would_exceed(1) is False
    assert budget.snapshot()["running"] == {}


def test_overdue_expires_first_and_reports_live_tasks(clock: FakeClock):
    budget = make(clock, max_tasks=3, max_minutes=5.0)
    budget.acquire("task-1")
    budget.acquire("task-2")
    clock.advance(2 * 60)
    budget.acquire("task-3")
    # One is past the wall clock, one is not; the fresh acquire also triggers expiry.
    clock.advance(3 * 60 + 1)
    assert budget.overdue() == ["task-3"]
    snapshot = budget.snapshot()
    assert list(snapshot["running"]) == ["task-3"]
    assert snapshot["running"]["task-3"]["tokens"] == 0
    assert budget.release_all() == ["task-3"]


def test_snapshot_reports_limits_and_running_tasks(clock: FakeClock):
    budget = make(clock, max_tasks=3, max_minutes=7.0, max_tokens=900)
    budget.acquire("task-1")
    budget.charge("task-1", 40)
    snapshot = budget.snapshot()
    assert snapshot["limits"] == {"maxTasks": 3, "maxMinutes": 7.0, "maxTokens": 900}
    assert list(snapshot["running"]) == ["task-1"]
    assert snapshot["running"]["task-1"]["tokens"] == 40
    assert snapshot["tokensSpent"] == 40
    assert snapshot["tokensRemaining"] == 860


# -- concurrency -----------------------------------------------------------


def test_concurrent_acquires_never_exceed_the_slot_limit(clock: FakeClock):
    budget = make(clock, max_tasks=2)
    acquired: list[str] = []
    refused: list[str] = []

    def worker(index: int) -> None:
        try:
            budget.acquire(f"task-{index}")
            acquired.append(f"task-{index}")
        except BudgetError:
            refused.append(f"task-{index}")

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(acquired) == 2
    assert len(refused) == 4
