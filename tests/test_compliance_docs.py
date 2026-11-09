"""Task D: the legal drafts must stay honest about what the code does and what is unfinished.

These are documentation tests, but they guard two things that could quietly go wrong:

* a draft losing its "HUMAN REVIEW REQUIRED" marker and starting to look approved;
* the code enabling real payments while the policy still says they are disabled.
"""

from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LEGAL = ROOT / "docs" / "legal"
DRAFTS = (
    "TERMS_OF_SERVICE.md",
    "PRIVACY_POLICY.md",
    "DATA_DELETION_POLICY.md",
    "AI_USAGE_POLICY.md",
    "COMPLIANCE_CHECKLIST.md",
)


@pytest.mark.parametrize("name", DRAFTS)
def test_every_draft_is_marked_as_unreviewed(name):
    text = (LEGAL / name).read_text(encoding="utf-8")
    assert "草案" in text or "DRAFT" in text
    assert "HUMAN REVIEW REQUIRED" in text, f"{name} lost its review marker"
    assert re.search(r"状态[:：]\s*草案", text) or "DRAFT — HUMAN REVIEW" in text


def test_the_index_lists_every_draft():
    index = (LEGAL / "README.md").read_text(encoding="utf-8")
    for name in DRAFTS:
        assert name in index, f"{name} is missing from docs/legal/README.md"


def test_real_payments_are_still_refused_by_the_code():
    from runtime.billing.payments import LIVE_PROVIDERS, LivePaymentsRefused, resolve_provider

    assert LIVE_PROVIDERS, "the refused provider list must not be empty"
    for provider in sorted(LIVE_PROVIDERS):
        with pytest.raises(LivePaymentsRefused):
            resolve_provider(provider, secret=b"s" * 32)
    sandbox = resolve_provider("sandbox", secret=b"s" * 32)
    assert sandbox.name == "sandbox"


def test_the_checklist_does_not_claim_payment_compliance():
    checklist = (LEGAL / "COMPLIANCE_CHECKLIST.md").read_text(encoding="utf-8")
    assert "真实支付保持禁用" in checklist
    payment_rows = [line for line in checklist.splitlines() if line.startswith("| 2.")]
    assert payment_rows, "the payment section must exist"
    assert any("✅" in line for line in payment_rows), "the disabled-by-code fact should be recorded"
    assert sum(1 for line in payment_rows if "✅" in line) == 1, (
        "only the 'payments disabled' row may be ticked; anything else would be a claim nobody verified"
    )


def test_the_retention_numbers_in_the_policy_match_the_code():
    """A policy that disagrees with retention behaviour is worse than no policy."""

    from runtime.cloud.settings import DEFAULT_SESSION_MINUTES, Settings

    policy = (LEGAL / "PRIVACY_POLICY.md").read_text(encoding="utf-8")
    assert f"{DEFAULT_SESSION_MINUTES}" in policy, "session retention must appear in the policy"
    assert DEFAULT_SESSION_MINUTES == 10080, "policy text says seven days"
    settings = Settings(
        environment="test",
        database_url="",
        master_key=b"0" * 32,
        allowed_origins=(),
        data_dir=ROOT / ".work",
        object_store_dir=ROOT / ".work" / "objects",
    )
    assert settings.session_minutes == DEFAULT_SESSION_MINUTES

    deploy = (ROOT / "deploy" / "scripts" / "limits.env").read_text(encoding="utf-8")
    assert "KEEP_DAYS=7" in deploy
    assert "7 天" in policy and "KEEP_DAYS=7" in policy


def test_the_deletion_policy_matches_the_implementation():
    policy = (LEGAL / "DATA_DELETION_POLICY.md").read_text(encoding="utf-8")
    source = (ROOT / "runtime" / "cloud" / "privacy.py").read_text(encoding="utf-8")
    for key in ("ownedWorkspacesTransferred", "ownedWorkspacesDeleted", "cancelledSubscriptions"):
        assert key in policy and key in source, f"{key} must be described the same way in both places"
    assert '"confirm"' in policy or "confirm" in policy
    app = (ROOT / "runtime" / "cloud" / "app.py").read_text(encoding="utf-8")
    assert "nothing was deleted" in app, "the confirm gate must still exist in the API"


def test_the_ai_policy_does_not_claim_researchclaw():
    policy = (LEGAL / "AI_USAGE_POLICY.md").read_text(encoding="utf-8")
    assert "AutoResearchClaw" in policy
    assert "未接入" in policy, "the policy must state that ARC is not integrated"
