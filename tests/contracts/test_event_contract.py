"""The published contract must match what the adapter actually emits (P0C-06).

`packages/contracts` is a copy of the vocabulary the runtime uses. If the two ever
drift, the desktop would silently drop events it no longer recognises, so this test
fails on drift instead of letting it ship.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from packages.contracts.python import rf_contracts as contract  # noqa: E402
from runtime.adapters.openhands import events as adapter  # noqa: E402


def test_event_type_sets_match_the_adapter() -> None:
    assert set(contract.EVENT_TYPES) == set(adapter.EVENT_TYPES)


def test_schema_string_matches_the_adapter() -> None:
    assert contract.SCHEMA == adapter.SCHEMA == "rf.task.event.v1"


def test_terminal_events_match() -> None:
    assert set(contract.TERMINAL_EVENT_TYPES) == {"task.completed", "task.failed", "task.cancelled"}


def test_typescript_and_python_vocabularies_agree() -> None:
    ts = (REPO / "packages" / "contracts" / "ts" / "index.ts").read_text(encoding="utf-8")
    for kind in contract.EVENT_TYPES:
        assert f'"{kind}"' in ts, kind


def test_real_p0_logs_validate() -> None:
    logs = sorted((REPO / "workspaces").glob("p0b-*/execution.log"))
    assert logs, "P0-B evidence is missing; run scripts/p0b_run.py first"
    for log in logs:
        records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert records, log
        problems = [problem for record in records for problem in contract.validate_record(record)]
        assert not problems, f"{log.name}: {problems[:5]}"
        assert [record["seq"] for record in records] == list(range(1, len(records) + 1))
        assert contract.derive_run_state(records) in {"completed", "failed", "cancelled", "running", "unknown"}
