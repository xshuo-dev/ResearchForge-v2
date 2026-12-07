"""Regression tests for the auditor round-2 fixes (policy/dag/workspace/pricing/store/thesis)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from runtime.harness.dag_scheduler import DagNode, DagScheduler
from runtime.harness.policy import quote_command, split_command
from runtime.harness.pricing import PricingRegistry
from runtime.harness.workspace_policy import changed_paths
from runtime.sidecar.store import Store
from runtime.thesis.literature import _abstract_from_inverted_index


def test_split_command_round_trips_quoted_arguments():
    # Windows-style paths with spaces and embedded quotes must survive the
    # quote -> split -> exec round trip (the approval form stores argv quoted).
    argv = [r"C:\Program Files\Tool\run.exe", "say \"hi\"", "a b"]
    assert split_command(quote_command(argv)) == argv


def test_dag_validate_rejects_duplicate_node_ids():
    scheduler = DagScheduler.__new__(DagScheduler)
    nodes = [
        DagNode("n1", "A", "p1", []),
        DagNode("n1", "B", "p2", []),
    ]
    with pytest.raises(ValueError, match="duplicate node ids"):
        scheduler.validate(nodes)


def test_changed_paths_detects_deletions():
    before = {"a.txt": (1, 2), "b.txt": (3, 4)}
    after = {"a.txt": (1, 2)}
    assert changed_paths(before, after) == ["b.txt"]


def test_compute_cost_includes_cache_tokens():
    class _StubStore:
        def get_model_pricing(self, model):
            return {
                "model": model,
                "input_price_per_1k": 2.0,
                "output_price_per_1k": 4.0,
                "cache_price_per_1k": 0.5,
            }

    registry = PricingRegistry(_StubStore())
    cost = registry.compute_cost(
        "gpt-x",
        {"prompt_tokens": 1000, "completion_tokens": 500, "cache_read_tokens": 2000},
    )
    # 2.0 (input) + 2.0 (output) + 1.0 (cache discount) — cache tokens were
    # silently unpriced before the fix.
    assert cost["cost"] == pytest.approx(5.0)


def test_abstract_from_inverted_index_rebuilds_text():
    index = {"hello": [0], "world": [1]}
    assert _abstract_from_inverted_index(index) == "hello world"
    assert _abstract_from_inverted_index({}) == ""
    assert _abstract_from_inverted_index("not a dict") == ""


def _store(scratch: Path) -> Store:
    return Store(scratch / "db")


def test_list_logs_clamps_limit(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        for i in range(3):
            store.add_log_entry(project["project_id"], f"e{i}", "info", message=str(i))
        # limit=0 / negative must clamp to a bounded result, not raise or scan unbounded.
        assert len(store.list_logs(project["project_id"], limit=0)) == 1
        assert len(store.list_logs(project["project_id"], limit=-5)) == 1
        assert len(store.list_logs(project["project_id"], limit=2)) == 2
        assert len(store.list_logs(project["project_id"], limit=100000)) == 3
    finally:
        store.close()


def test_decide_approval_concurrent_decisions_do_not_lose_one(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "t")
        run = store.add_run(task["task_id"], 1, "echo hi", str(scratch))
        approval = store.request_approval(task["task_id"], run["run_id"], "command", {"c": "echo hi"})
        approval_id = approval["approval_id"]

        results: list[dict] = []
        barrier = threading.Barrier(2)

        def decide(decision: str) -> None:
            barrier.wait()
            results.append(store.decide_approval(approval_id, decision))

        t1 = threading.Thread(target=decide, args=("approved",))
        t2 = threading.Thread(target=decide, args=("denied",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Both callers see the same decided approval; exactly one decision wins.
        decided = store.get_approval(approval_id)
        assert decided["decision"] in {"approved", "denied"}
        assert results[0]["decision"] == decided["decision"]
        assert results[1]["decision"] == decided["decision"]
    finally:
        store.close()
