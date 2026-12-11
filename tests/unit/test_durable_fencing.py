"""P3.1 F-03: lease ownership, strictly increasing fences and stale writers."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
)
from runtime.sidecar.store import Store, StoreError


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _running(
    engine: DurableTaskEngine, project: dict[str, Any], task_id: str
) -> None:
    engine.register(project["project_id"], "fencing", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)


def test_eight_workers_claim_exactly_one_lease(
    durable_store: Store, durable_project: dict[str, Any]
):
    durable_store.add_task(
        durable_project["project_id"], "claim", task_id="task_claim8"
    )
    engines = [
        DurableTaskEngine(durable_store, worker_id=f"worker-{i}") for i in range(8)
    ]
    barrier = threading.Barrier(8)
    outcomes: list[tuple[str, bool]] = []
    errors: list[str] = []
    lock = threading.Lock()

    def claim(engine: DurableTaskEngine) -> None:
        try:
            barrier.wait(timeout=5)
            won = engine.acquire("task_claim8", ttl_s=60)
            with lock:
                outcomes.append((engine.worker_id, won))
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            with lock:
                errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=claim, args=(engine,)) for engine in engines]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sum(1 for _, won in outcomes if won) == 1
    assert sum(1 for _, won in outcomes if not won) == 7
    winner_id = next(worker_id for worker_id, won in outcomes if won)
    winner = next(engine for engine in engines if engine.worker_id == winner_id)
    assert winner.lease_owner("task_claim8") == winner.worker_id
    assert winner.lease_token("task_claim8") == 1


def test_stale_worker_is_rejected_on_every_write_entry(
    durable_store: Store, durable_project: dict[str, Any]
):
    clock = FakeClock()
    a = DurableTaskEngine(durable_store, worker_id="worker-a", clock=clock)
    b = DurableTaskEngine(durable_store, worker_id="worker-b", clock=clock)
    _running(a, durable_project, "task_fence_all")
    assert a.acquire("task_fence_all", ttl_s=10) is True
    token_a = a.lease_token("task_fence_all")
    assert token_a is not None

    clock.advance(20)
    assert b.acquire("task_fence_all", ttl_s=60) is True
    token_b = b.lease_token("task_fence_all")
    assert token_b is not None and token_b > token_a

    with pytest.raises(DurableError) as caught:
        a.transition("task_fence_all", DurableState.SUCCEEDED)
    assert caught.value.code in {"FENCING_TOKEN_STALE", "LEASE_NOT_HELD"}

    with pytest.raises(DurableError) as caught:
        a.begin_tool("task_fence_all", attempt=1, tool_name="search", args={"q": 1})
    assert caught.value.code == "FENCING_TOKEN_STALE"

    with pytest.raises(DurableError) as caught:
        a.record_effect(
            "task_fence_all", effect_key="http:1", provider="http", status="pending"
        )
    assert caught.value.code == "FENCING_TOKEN_STALE"

    with pytest.raises(DurableError) as caught:
        a.write_checkpoint("task_fence_all", attempt=1, payload={"stale": True})
    assert caught.value.code == "FENCING_TOKEN_STALE"

    with pytest.raises(StoreError) as caught:
        a.store.append_events(
            [
                {
                    "task_id": "task_fence_all",
                    "run_id": "",
                    "type": "runtime.log",
                    "payload": {"stale": True},
                }
            ],
            worker_id="worker-a",
            fencing_token=token_a,
        )
    assert any(
        code in str(caught.value)
        for code in ("LEASE_NOT_HELD", "LEASE_EXPIRED", "FENCING")
    )

    with pytest.raises(StoreError):
        a.store.set_task_state(
            "task_fence_all", "running", worker_id="worker-a", fencing_token=token_a
        )

    # The current holder still writes normally.
    assert (
        b.transition(
            "task_fence_all", DurableState.SUCCEEDED, fencing_token=token_b
        )
        is DurableState.SUCCEEDED
    )


def test_renewal_advances_the_fence_and_invalidates_the_previous_token(
    durable_store: Store, durable_project: dict[str, Any]
):
    engine = DurableTaskEngine(durable_store, worker_id="renewer")
    engine.register(durable_project["project_id"], "renew", task_id="task_renew")
    assert engine.acquire("task_renew", ttl_s=60) is True
    first = engine.lease_token("task_renew")
    assert engine.acquire("task_renew", ttl_s=60) is True
    second = engine.lease_token("task_renew")
    assert first is not None and second is not None and second == first + 1

    with pytest.raises(DurableError) as caught:
        engine.transition(
            "task_renew",
            DurableState.QUEUED,
            worker_id="renewer",
            fencing_token=first,
        )
    assert caught.value.code == "FENCING_TOKEN_STALE"

    assert (
        engine.transition(
            "task_renew",
            DurableState.QUEUED,
            worker_id="renewer",
            fencing_token=second,
        )
        is DurableState.QUEUED
    )


def test_expired_lease_can_be_taken_over_but_the_old_owner_stays_fenced(
    durable_store: Store, durable_project: dict[str, Any]
):
    clock = FakeClock()
    old = DurableTaskEngine(durable_store, worker_id="old", clock=clock)
    new = DurableTaskEngine(durable_store, worker_id="new", clock=clock)
    _running(old, durable_project, "task_expired")
    assert old.acquire("task_expired", ttl_s=1) is True
    old_token = old.lease_token("task_expired")

    clock.advance(2)
    assert new.acquire("task_expired", ttl_s=60) is True
    assert new.lease_owner("task_expired") == "new"
    with pytest.raises(DurableError) as caught:
        old.record_effect(
            "task_expired", effect_key="late", provider="http", status="pending"
        )
    assert caught.value.code == "FENCING_TOKEN_STALE"
    assert old.heartbeat("task_expired", fencing_token=old_token) is False


def test_direct_store_writer_without_credentials_is_fenced(
    durable_store: Store, durable_project: dict[str, Any]
):
    engine = DurableTaskEngine(durable_store, worker_id="owner")
    _running(engine, durable_project, "task_direct")
    assert engine.acquire("task_direct", ttl_s=60) is True

    # Same Store object: the engine registered its credentials, so adapter
    # telemetry keeps working.
    assert (
        durable_store.append_events(
            [
                {
                    "task_id": "task_direct",
                    "run_id": "",
                    "type": "runtime.log",
                    "payload": {"adapter": True},
                }
            ]
        )
        == 1
    )

    second = Store(durable_store.path)
    try:
        with pytest.raises(StoreError) as caught:
            second.append_events(
                [
                    {
                        "task_id": "task_direct",
                        "run_id": "",
                        "type": "runtime.log",
                        "payload": {"foreign": True},
                    }
                ]
            )
        assert "LEASE_NOT_HELD" in str(caught.value)
        with pytest.raises(StoreError):
            second.set_task_state("task_direct", "failed")
    finally:
        second.close()


def test_recovery_advances_the_fence_and_blocks_pre_crash_tokens(
    durable_store: Store, durable_project: dict[str, Any]
):
    engine = DurableTaskEngine(durable_store, worker_id="crashy")
    _running(engine, durable_project, "task_fence_recover")
    token = engine.lease_token("task_fence_recover")
    assert token is not None

    assert engine.recover(force=True)[0]["ok"] is True
    assert engine.state("task_fence_recover") is DurableState.INTERRUPTED
    row = durable_store.get_task("task_fence_recover")
    assert int(row["fencing_token"]) > token

    with pytest.raises(DurableError) as caught:
        engine.transition(
            "task_fence_recover",
            DurableState.QUEUED,
            worker_id="crashy",
            fencing_token=token,
        )
    assert caught.value.code == "FENCING_TOKEN_STALE"

    plan = engine.resume("task_fence_recover", worker_id="resumer")
    assert plan.state is DurableState.QUEUED
    assert engine.lease_owner("task_fence_recover") == "resumer"
    assert engine.lease_token("task_fence_recover") > int(row["fencing_token"])
