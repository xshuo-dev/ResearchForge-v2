"""Plans, credits, pricing and usage accounting (P6-01..P6-04).

Everything here runs against the real PostgreSQL database created by
`tests/cloud/conftest.py`; nothing is mocked. The assertions that matter most are the
negative ones: a grant replayed is not a second grant, a charge that cannot be covered
is refused, and an unpriced model reports *unknown* rather than zero.
"""

from __future__ import annotations

import pytest

from runtime.billing import (
    CreditLedger,
    HoldAlreadyClosed,
    HoldNotFound,
    InsufficientCredits,
    LedgerError,
    PlanCatalog,
    PlanError,
    PricingRegistry,
    UsageAccounting,
)


@pytest.fixture()
def billing_parts(db):
    plans = PlanCatalog(db)
    plans.seed()
    ledger = CreditLedger(db)
    pricing = PricingRegistry(db)
    usage = UsageAccounting(db, pricing=pricing, ledger=ledger)
    return plans, ledger, pricing, usage


# -- plans --------------------------------------------------------------
def test_catalogue_is_seeded_once_and_ordered_by_tier(billing_parts):
    plans, _, _, _ = billing_parts
    assert plans.seed() == {"plans": 3}
    listed = plans.all()
    assert [row["planId"] for row in listed] == ["free", "pro", "team"]
    assert [row["monthlyCents"] for row in listed] == [0, 3_900, 14_900]
    assert plans.get("free").max_concurrent_tasks == 1
    assert plans.get("team").gpu_allowed is True


def test_unknown_plan_is_a_404_not_a_default(billing_parts):
    plans, _, _, _ = billing_parts
    with pytest.raises(PlanError) as raised:
        plans.get("enterprise-unlimited")
    assert raised.value.status == 404


def test_upgrade_is_immediate_and_downgrade_waits_and_keeps_data(billing_parts):
    plans, _, _, _ = billing_parts
    up = plans.check_transition("free", "pro")
    assert up["direction"] == "upgrade"
    assert up["effective"] == "immediately"
    assert up["dataDeleted"] is False
    down = plans.check_transition("team", "free")
    assert down["direction"] == "downgrade"
    assert down["effective"] == "at period end"
    assert set(down["limitsThatShrink"]) == {"maxConcurrentTasks", "maxSeats", "monthlyCredits"}
    assert down["dataDeleted"] is False


def test_free_plan_cannot_be_downgraded_and_same_plan_is_a_conflict(billing_parts):
    plans, _, _, _ = billing_parts
    with pytest.raises(PlanError) as raised:
        plans.check_transition("free", "free")
    assert raised.value.status == 409
    with pytest.raises(PlanError) as raised:
        plans.check_transition("pro", "pro")
    assert raised.value.status == 409


def test_concurrent_task_limit_comes_from_the_plan(billing_parts, account):
    plans, _, _, _ = billing_parts
    acc = account()
    allowed = plans.may_run_task(workspace_id=acc.workspace_id, running=0)
    assert allowed["allowed"] is True and allowed["limit"] == 1
    refused = plans.may_run_task(workspace_id=acc.workspace_id, running=1)
    assert refused["allowed"] is False
    assert "allows 1 concurrent" in refused["reason"]


# -- ledger -------------------------------------------------------------
def test_ledger_balance_is_the_sum_and_replay_is_a_no_op(billing_parts, account):
    _, ledger, _, _ = billing_parts
    acc = account()
    first = ledger.grant(
        workspace_id=acc.workspace_id, credits=1_000, reason="signup", idempotency_key="grant-1"
    )
    assert first == {
        "applied": True,
        "duplicate": False,
        "delta": 1_000,
        "reason": "signup",
        "balance": 1_000,
    }
    replay = ledger.grant(
        workspace_id=acc.workspace_id, credits=1_000, reason="signup", idempotency_key="grant-1"
    )
    assert replay["applied"] is False and replay["duplicate"] is True
    assert replay["balance"] == 1_000
    assert ledger.balance(workspace_id=acc.workspace_id) == 1_000
    assert len(ledger.entries(workspace_id=acc.workspace_id)) == 1


def test_ledger_refuses_charges_it_cannot_cover(billing_parts, account):
    _, ledger, _, _ = billing_parts
    acc = account()
    ledger.grant(workspace_id=acc.workspace_id, credits=10, reason="signup", idempotency_key="g")
    with pytest.raises(InsufficientCredits) as raised:
        ledger.spend(
            workspace_id=acc.workspace_id, credits=11, reason="overrun", idempotency_key="s"
        )
    assert raised.value.status == 402
    assert raised.value.available == 10
    assert raised.value.requested == 11
    # The failed charge left no row behind.
    assert ledger.balance(workspace_id=acc.workspace_id) == 10


def test_ledger_rejects_meaningless_entries(billing_parts, account):
    _, ledger, _, _ = billing_parts
    acc = account()
    with pytest.raises(LedgerError):
        ledger.record(workspace_id=acc.workspace_id, delta=0, reason="nothing", idempotency_key="z")
    with pytest.raises(LedgerError):
        ledger.record(workspace_id=acc.workspace_id, delta=-5, reason="sneaky", idempotency_key="n")
    with pytest.raises(LedgerError):
        ledger.grant(workspace_id=acc.workspace_id, credits=0, reason="nothing", idempotency_key="g0")
    with pytest.raises(LedgerError):
        ledger.spend(workspace_id=acc.workspace_id, credits=5, reason="x", idempotency_key="")
    assert ledger.balance(workspace_id=acc.workspace_id) == 0


# -- pricing ------------------------------------------------------------
def test_unpriced_model_reports_unknown_never_zero(billing_parts):
    _, _, pricing, _ = billing_parts
    priced = pricing.cost_for(model="does-not-exist", prompt_tokens=10_000, completion_tokens=1_000)
    assert priced["costMicroUsd"] is None
    assert priced["status"] == "unknown"
    assert "never zero" in pricing.lookup("does-not-exist")["reason"]
    hold = pricing.estimate_hold(model="does-not-exist", max_prompt_tokens=10, max_completion_tokens=10)
    assert hold == {"heldMicroUsd": 0, "status": "unknown", "reason": "unpriced model: nothing to reserve"}


def test_priced_model_uses_integer_arithmetic(billing_parts):
    _, _, pricing, _ = billing_parts
    pricing.register(
        price_id="deepseek-flash-usd",
        model="deepseek-flash",
        prompt_micro_usd_per_mtok=140_000,  # 0.14 USD per million prompt tokens
        completion_micro_usd_per_mtok=280_000,
        source="test fixture",
    )
    billed = pricing.cost_for(model="deepseek-flash", prompt_tokens=1_000_000, completion_tokens=500_000)
    assert billed["status"] == "known"
    assert billed["basis"]["promptMicroUsd"] == 140_000
    assert billed["basis"]["completionMicroUsd"] == 140_000
    assert billed["costMicroUsd"] == 280_000
    # A single token still costs something: rounding is up, never to zero.
    tiny = pricing.cost_for(model="deepseek-flash", prompt_tokens=1, completion_tokens=0)
    assert tiny["costMicroUsd"] == 1


def test_price_registration_cannot_be_negative(billing_parts):
    _, _, pricing, _ = billing_parts
    with pytest.raises(Exception) as raised:
        pricing.register(
            price_id="bogus",
            model="bogus",
            prompt_micro_usd_per_mtok=-1,
            completion_micro_usd_per_mtok=10,
            source="test",
        )
    assert "negative" in str(raised.value)


# -- usage --------------------------------------------------------------
def test_usage_hold_settles_once_and_charges_credits(billing_parts, account):
    _, ledger, pricing, usage = billing_parts
    acc = account()
    ledger.grant(workspace_id=acc.workspace_id, credits=5_000, reason="signup", idempotency_key="g")
    pricing.register(
        price_id="p1",
        model="deepseek-flash",
        prompt_micro_usd_per_mtok=1_000_000,  # 1 micro-USD per token keeps the maths obvious
        completion_micro_usd_per_mtok=1_000_000,
        source="test fixture",
    )
    held = usage.reserve(
        workspace_id=acc.workspace_id,
        request_id="req-1",
        model="deepseek-flash",
        max_prompt_tokens=100,
        max_completion_tokens=50,
    )
    assert held["state"] == "held" and held["duplicate"] is False
    assert held["heldMicroUsd"] == 150

    settled = usage.settle(request_id="req-1", prompt_tokens=40, completion_tokens=10)
    assert settled["state"] == "settled"
    assert settled["costMicroUsd"] == 50
    assert settled["creditsCharged"] == -1
    assert settled["balance"] == 4_999

    with pytest.raises(HoldAlreadyClosed):
        usage.settle(request_id="req-1", prompt_tokens=1, completion_tokens=1)

    snapshot = usage.snapshot(workspace_id=acc.workspace_id)
    assert snapshot["settled"]["count"] == 1
    assert snapshot["held"]["count"] == 0
    assert snapshot["balance"] == 4_999


def test_reserve_is_idempotent_and_release_blocks_a_late_settle(billing_parts, account):
    _, ledger, _, usage = billing_parts
    acc = account()
    ledger.grant(workspace_id=acc.workspace_id, credits=100, reason="signup", idempotency_key="g")
    usage.reserve(workspace_id=acc.workspace_id, request_id="req-2", model="unpriced-model")
    again = usage.reserve(workspace_id=acc.workspace_id, request_id="req-2", model="unpriced-model")
    assert again["duplicate"] is True and again["state"] == "held"

    released = usage.release(request_id="req-2", reason="worker crashed")
    assert released["state"] == "released"
    assert usage.release(request_id="req-2")["duplicate"] is True

    with pytest.raises(HoldAlreadyClosed) as raised:
        usage.settle(request_id="req-2", prompt_tokens=5, completion_tokens=5)
    assert raised.value.status == 409
    with pytest.raises(HoldNotFound):
        usage.settle(request_id="never-existed", prompt_tokens=1, completion_tokens=1)


def test_unpriced_settle_records_usage_without_inventing_a_cost(billing_parts, account):
    _, ledger, _, usage = billing_parts
    acc = account()
    ledger.grant(workspace_id=acc.workspace_id, credits=10, reason="signup", idempotency_key="g")
    usage.reserve(workspace_id=acc.workspace_id, request_id="req-3", model="unpriced-model")
    settled = usage.settle(request_id="req-3", prompt_tokens=900, completion_tokens=100)
    assert settled["costMicroUsd"] is None
    assert settled["pricingStatus"] == "unknown"
    assert settled["creditsCharged"] is None
    assert settled["balance"] == 10  # nothing charged, and nothing lost either
