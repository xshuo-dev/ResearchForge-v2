"""P4.1: research capability HTTP routes over the real sidecar dispatch.

Drives the same ``Sidecar.handle`` path the HTTP handler uses, so route wiring, the registry and
the project gate are exercised end-to-end without a live socket.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.research.registry import CapabilityRegistry
from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store
from runtime.thesis.project_manager import ResearchProjectService


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    store = Store(state / "rf.db")
    store.migrate()
    server = Sidecar(state, store, "cap-route-token", projects)
    # the dispatch path is in-process; nothing is bound to a socket, so no stop is needed
    yield server


@pytest.fixture()
def project(sidecar: Sidecar) -> str:
    svc = ResearchProjectService(sidecar.store)
    return svc.create_project("cap", str(sidecar.root / "proj"))["project_id"]


def _call(server: Sidecar, path: str, method: str, payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return server.handle(method, f"/v1{path}", body)


def test_list_capabilities_route(sidecar: Sidecar):
    status, payload = _call(sidecar, "/research/capabilities", "GET")
    assert status == 200, payload
    assert payload["count"] == 8
    assert {item["capabilityId"] for item in payload["capabilities"]} == {
        "literature_search",
        "literature_parse",
        "literature_summarize",
        "evidence_extraction",
        "claim_verification",
        "citation_verification",
        "python_analysis",
        "paper_generation",
    }


def test_get_one_capability_route(sidecar: Sidecar):
    status, payload = _call(sidecar, "/research/capabilities/literature_search", "GET")
    assert status == 200, payload
    assert payload["capability"]["capabilityId"] == "literature_search"
    assert payload["capability"]["inputSchema"]["required"] == ["projectId", "query"]


def test_get_unknown_capability_is_a_missing_resource(sidecar: Sidecar):
    status, payload = _call(sidecar, "/research/capabilities/nope", "GET")
    assert status == 404, payload
    assert "unknown capability" in payload["error"]


def test_execute_route_runs_a_real_capability(sidecar: Sidecar, project: str):
    status, payload = _call(
        sidecar,
        "/research/capabilities/python_analysis/execute",
        "POST",
        {"projectId": project, "code": "print(6 * 7)"},
    )
    assert status == 200, payload
    assert payload["capabilityId"] == "python_analysis"
    assert payload["result"]["status"] == "ok"
    assert payload["result"]["stdoutTail"].strip() == "42"


def test_execute_route_refuses_a_missing_required_argument(sidecar: Sidecar, project: str):
    status, payload = _call(
        sidecar, "/research/capabilities/literature_search/execute", "POST", {"projectId": project}
    )
    assert status == 400, payload
    assert "requires 'query'" in payload["error"]


def test_execute_route_refuses_an_unknown_project(sidecar: Sidecar):
    status, payload = _call(
        sidecar,
        "/research/capabilities/python_analysis/execute",
        "POST",
        {"projectId": "prj_missing", "code": "print(1)"},
    )
    assert status == 400, payload
    assert "no project with id" in payload["error"]


def test_execute_route_rejects_a_non_object_body(sidecar: Sidecar):
    status, payload = sidecar.handle(
        "POST", "/v1/research/capabilities/python_analysis/execute", b'["not", "an", "object"]'
    )
    assert status == 400, payload
    assert payload["error"] == "body must be a JSON object"


def test_unknown_capability_execute_is_a_bad_request(sidecar: Sidecar, project: str):
    status, payload = _call(
        sidecar, "/research/capabilities/ghost/execute", "POST", {"projectId": project}
    )
    assert status == 400, payload
    assert "unknown capability" in payload["error"]


def test_registry_is_the_object_the_routes_use(sidecar: Sidecar):
    assert isinstance(sidecar.capabilities, CapabilityRegistry)
    assert sidecar.capabilities.has("paper_generation")
