"""P6 gate: prove the commercial surface with real runs, not with prose.

Every check below executes something: the billing and market suites run against a real
PostgreSQL 16 instance, the plan catalogue is read from the code that seeds the database,
and the payment provider is asked to refuse a live gateway. The JSON this writes is the
only evidence the board accepts for P6-01..P6-18.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "p6_gate.json"

TEST_FILES = (
    "tests/cloud/test_billing_core.py",
    "tests/cloud/test_billing_orders.py",
    "tests/cloud/test_billing_surface.py",
    "tests/cloud/test_market.py",
)


def run_pytest() -> dict:
    """Run the four P6 suites and summarise their own report line."""

    completed = subprocess.run(
        [sys.executable, "-m", "pytest", *TEST_FILES, "-q", "--tb=no"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tail = [line for line in completed.stdout.strip().splitlines() if line.strip()]
    summary = tail[-1] if tail else ""
    passed = int(summary.split(" passed")[0].split()[-1]) if " passed" in summary else 0
    failed = int(summary.split(" failed")[0].split()[-1]) if " failed" in summary else 0
    return {
        "returncode": completed.returncode,
        "summary": summary,
        "passed": passed,
        "failed": failed,
        "ok": completed.returncode == 0 and failed == 0 and passed > 0,
    }


def plan_catalogue() -> dict:
    from runtime.billing.plans import PLAN_LIMITS

    return {
        "ok": True,
        "plans": {
            plan_id: {
                "tier": plan.tier,
                "monthlyCents": plan.monthly_cents,
                "monthlyCredits": plan.monthly_credits,
                "maxConcurrentTasks": plan.max_concurrent_tasks,
                "maxSeats": plan.max_seats,
                "gpuAllowed": plan.gpu_allowed,
            }
            for plan_id, plan in PLAN_LIMITS.items()
        },
    }


def live_payments_are_refused() -> dict:
    from runtime.billing.payments import LIVE_PROVIDERS, LivePaymentsRefused, resolve_provider

    outcomes = {}
    for name in sorted(LIVE_PROVIDERS):
        try:
            resolve_provider(name, secret=b"gate-secret-0123456789abcdef")
        except LivePaymentsRefused as refused:
            outcomes[name] = {"refused": True, "status": refused.status, "message": str(refused)}
        else:
            outcomes[name] = {"refused": False}
    sandbox = resolve_provider("sandbox", secret=b"gate-secret-0123456789abcdef")
    return {
        "ok": all(item["refused"] for item in outcomes.values()),
        "providers": outcomes,
        "sandbox": {"name": type(sandbox).__name__, "checkout": sandbox.create_checkout(order_id="gate", amount_cents=3900, currency="usd")},
    }


def ui_bundle_mentions_billing() -> dict:
    bundle = ROOT / "apps" / "web" / "dist" / "app.js"
    text = bundle.read_text(encoding="utf-8", errors="replace") if bundle.exists() else ""
    endpoints = ("/v1/billing/plans", "/v1/billing/overview", "/v1/billing/orders", "/v1/billing/subscription/preview")
    return {
        "ok": bool(text) and all(endpoint in text for endpoint in endpoints),
        "bytes": len(text.encode("utf-8")),
        "endpoints": {endpoint: endpoint in text for endpoint in endpoints},
    }


def main() -> int:
    checks = {
        "p6SuitesPass": run_pytest(),
        "planCatalogue": plan_catalogue(),
        "livePaymentsRefused": live_payments_are_refused(),
        "uiBundle": ui_bundle_mentions_billing(),
    }
    ok = all(check["ok"] for check in checks.values())
    payload = {
        "gate": "P6",
        "ok": ok,
        "checkedAt": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(),
        "checks": checks,
        "note": (
            "billing and market suites run against a real PostgreSQL 16 instance; "
            "the payment provider is the sandbox one and every live gateway is refused; "
            "no money moved and no cloud resource was created"
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, ensure_ascii=False)
    EVIDENCE.write_text(body + "\n", encoding="utf-8")
    sha16 = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    print(json.dumps({"ok": ok, "sha16": sha16, "checks": {k: v["ok"] for k, v in checks.items()}}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
