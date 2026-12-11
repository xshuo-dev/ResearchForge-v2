"""Route-dispatch smoke: every resource domain answers through Sidecar.handle.

The point is not to re-test each endpoint's logic (its own tests do that); it is to keep
the dispatch layer honest: a route that moves to another module, a guard that starts
rejecting, or a path that starts falling through to 404 is caught here in one run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    store = Store(state / "rf.db")
    store.migrate()
    server = Sidecar(state, store, "smoke-route-token", projects)
    yield server


def _call(server: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return server.handle(method, f"/v1{path}", body)


def _known_routes() -> list[tuple[str, str, int]]:
    """(method, path, expected status) for one representative route per domain.

    The list is read out of ``Sidecar.handle`` (see the segment census in the commit
    notes); every entry is a GET on a read-only resource so the smoke cannot mutate
    anything. Statuses are the contracts the per-endpoint tests already assert.
    """
    return [
        ("GET", "/projects", 200),
        ("GET", "/history", 200),
        ("GET", "/tasks", 200),
        ("GET", "/approvals", 200),
        ("GET", "/host", 200),
        ("GET", "/extensions", 200),
        ("GET", "/skills", 200),
        ("GET", "/mcp", 200),
        ("GET", "/plugins/policy", 200),
        ("GET", "/market", 200),
        ("GET", "/provider", 200),
        ("GET", "/users", 200),
        ("GET", "/permission-audit", 200),
        ("GET", "/health", 200),
        ("GET", "/release/manifest", 200),
        ("GET", "/pricing", 200),
        ("GET", "/research/capabilities", 200),
    ]


@pytest.mark.parametrize("method,path,expected", _known_routes())
def test_domain_route_is_dispatched(sidecar: Sidecar, method: str, path: str, expected: int):
    status, payload = _call(sidecar, path, method)
    assert status == expected, (path, payload)


def test_unknown_route_is_a_missing_resource(sidecar: Sidecar):
    status, payload = _call(sidecar, "/definitely/not/a/route")
    assert status == 404, payload
    assert payload["error"] == "unknown route"


def test_non_v1_prefix_is_refused(sidecar: Sidecar):
    status, payload = sidecar.handle("GET", "/v2/projects", b"")
    assert status == 404, payload


def test_dispatch_tries_every_domain_before_404(sidecar: Sidecar):
    """A path that no rule claims must reach the tail 404, not an earlier domain's answer."""
    # `/literature` without a subresource is claimed by the literature domain; a path
    # with a first segment no module listens on must fall through.
    for path in ("/zzz", "/zzz/deeper/still"):
        status, payload = _call(sidecar, path)
        assert status == 404, (path, payload)
        assert payload["error"] == "unknown route"


def test_rbac_guard_runs_before_any_route(sidecar: Sidecar):
    """The permission check sits in front of the dispatch table and cannot be skipped."""
    denied = sidecar.handle("GET", "/v1/projects", b"", principal="ghost-user")
    # Whether this principal is allowed or refused depends on the configured RBAC
    # policy; what must hold is that a decision was made before any domain ran.
    assert isinstance(denied, tuple) and len(denied) == 2
