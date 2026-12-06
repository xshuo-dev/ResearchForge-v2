"""RC21.3: project-scoped RBAC enforced on the server, over a real SQLite store."""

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


def _project(sidecar: Sidecar) -> str:
    status, payload = _call(sidecar, "/projects", "POST", {"name": "RBAC Project"})
    assert status == 200
    return payload["project"]["project_id"]


def test_migration_seeds_local_owner(sidecar: Sidecar):
    assert sidecar.store.schema_version == 33
    status, payload = _call(sidecar, "/users")
    assert status == 200
    assert payload["users"][0]["user_id"] == "local-owner"
    assert payload["users"][0]["role"] == "admin"


def test_create_project_grants_owner(sidecar: Sidecar):
    project_id = _project(sidecar)
    status, payload = _call(sidecar, f"/projects/{project_id}/members")
    assert status == 200
    assert payload["members"][0]["user_id"] == "local-owner"
    assert payload["members"][0]["role"] == "owner"


def test_unknown_principal_is_forbidden(sidecar: Sidecar):
    project_id = _project(sidecar)
    status, payload = _call(sidecar, f"/projects/{project_id}/plan", principal="ghost")
    assert status == 403
    assert "unknown user" in payload["error"]


def test_non_member_is_denied_and_audited(sidecar: Sidecar):
    project_id = _project(sidecar)
    _call(sidecar, "/users", "POST", {"userId": "alice", "displayName": "Alice"})

    status, payload = _call(sidecar, f"/projects/{project_id}/plan", principal="alice")
    assert status == 403
    assert "lacks view" in payload["error"]

    _, audit = _call(sidecar, f"/permission-audit?projectId={project_id}")
    assert any(
        entry["user_id"] == "alice" and entry["allowed"] == 0 for entry in audit["entries"]
    )


def test_viewer_reads_but_cannot_write(sidecar: Sidecar):
    project_id = _project(sidecar)
    _call(sidecar, "/users", "POST", {"userId": "bob"})
    _call(sidecar, f"/projects/{project_id}/members", "POST", {"userId": "bob", "role": "viewer"})

    status, _ = _call(sidecar, f"/projects/{project_id}/plan", principal="bob")
    assert status == 200

    status, payload = _call(
        sidecar, f"/projects/{project_id}/status", "POST", {"status": "paused"}, principal="bob"
    )
    assert status == 403
    assert "lacks edit" in payload["error"]


def test_editor_writes_but_cannot_manage_members(sidecar: Sidecar):
    project_id = _project(sidecar)
    _call(sidecar, "/users", "POST", {"userId": "carol"})
    _call(sidecar, f"/projects/{project_id}/members", "POST", {"userId": "carol", "role": "editor"})

    status, _ = _call(
        sidecar, f"/projects/{project_id}/status", "POST", {"status": "paused"}, principal="carol"
    )
    assert status == 200

    status, payload = _call(
        sidecar, f"/projects/{project_id}/members", "POST", {"userId": "bob", "role": "viewer"}, principal="carol"
    )
    assert status == 403
    assert "lacks owner" in payload["error"]


def test_project_list_is_filtered_per_principal(sidecar: Sidecar):
    mine = _project(sidecar)
    _call(sidecar, "/users", "POST", {"userId": "dave"})
    other = _project(sidecar)

    _, admin_list = _call(sidecar, "/projects")
    assert {item["project_id"] for item in admin_list["projects"]} >= {mine, other}

    _call(sidecar, f"/projects/{mine}/members", "POST", {"userId": "dave", "role": "viewer"})
    _, dave_list = _call(sidecar, "/projects", principal="dave")
    assert [item["project_id"] for item in dave_list["projects"]] == [mine]


def test_revoke_removes_access(sidecar: Sidecar):
    project_id = _project(sidecar)
    _call(sidecar, "/users", "POST", {"userId": "erin"})
    _call(sidecar, f"/projects/{project_id}/members", "POST", {"userId": "erin", "role": "viewer"})
    status, _ = _call(sidecar, f"/projects/{project_id}/plan", principal="erin")
    assert status == 200

    status, _ = _call(sidecar, f"/projects/{project_id}/members/erin", "DELETE")
    assert status == 200

    status, _ = _call(sidecar, f"/projects/{project_id}/plan", principal="erin")
    assert status == 403


def test_local_owner_cannot_be_revoked(sidecar: Sidecar):
    project_id = _project(sidecar)
    status, payload = _call(sidecar, f"/projects/{project_id}/members/local-owner", "DELETE")
    assert status == 400
    assert "cannot be removed" in payload["error"]


def test_non_admin_cannot_manage_users(sidecar: Sidecar):
    _call(sidecar, "/users", "POST", {"userId": "frank"})
    status, payload = _call(sidecar, "/users", principal="frank")
    assert status == 403
    assert "admin role required" in payload["error"]
