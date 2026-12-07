"""Regression: resource families (tasks / runs / dag runs / agent runs) must
enforce project RBAC on the server.

Before the fix, ``_rbac_guard`` only enforced membership for the ``projects``
and ``thesis`` families; every other family (tasks, runs, dag, agent, ...)
passed through with no project check, so any principal holding a valid
loopback token could read or mutate ANY project's tasks/runs/dag by id
(IDOR). These tests pin the deny-by-default behavior.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def sidecar(store: Store, scratch: Path) -> Sidecar:
    root = scratch / "projects"
    root.mkdir(parents=True, exist_ok=True)
    return Sidecar(scratch, store, "rbac-token", root)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None, principal: str = ""):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body, principal)


def _project(sidecar: Sidecar, name: str) -> str:
    status, payload = _call(sidecar, "/projects", "POST", {"name": name})
    assert status == 200
    return str(payload["project"]["project_id"])


def _intruder(sidecar: Sidecar) -> None:
    sidecar.rbac.create_user("intruder", "Intruder", role="member")


def test_task_route_enforces_project_membership(sidecar: Sidecar):
    _intruder(sidecar)
    project_a = _project(sidecar, "A")
    status, started = _call(
        sidecar, "/runs", "POST", {"projectId": project_a, "argv": ["echo", "hi"]}
    )
    assert status == 200
    task_id = str(started["taskId"])

    # A non-member principal must not read another project's task by id.
    status, _ = _call(sidecar, f"/tasks/{task_id}", principal="intruder")
    assert status == 403

    # The project owner still can.
    status, body = _call(sidecar, f"/tasks/{task_id}")
    assert status == 200
    assert body["task"]["task_id"] == task_id


def test_dag_run_route_enforces_project_membership(sidecar: Sidecar):
    _intruder(sidecar)
    project_b = _project(sidecar, "B")
    # Seed a dag run row directly (HTTP creation would start node execution).
    row = sidecar.store.add_dag_run(project_b, "research", "created", "prove something")
    dag_id = str(row["dag_id"])

    status, _ = _call(sidecar, f"/dag/runs/{dag_id}", principal="intruder")
    assert status == 403

    status, body = _call(sidecar, f"/dag/runs/{dag_id}")
    assert status == 200
    assert body["dag"]["dag_id"] == dag_id


def test_agent_run_creation_requires_membership(sidecar: Sidecar):
    _intruder(sidecar)
    project_c = _project(sidecar, "C")
    status, _ = _call(
        sidecar,
        "/agent/runs",
        "POST",
        {"projectId": project_c, "prompt": "do the work"},
        principal="intruder",
    )
    assert status == 403
