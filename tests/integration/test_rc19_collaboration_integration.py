"""RC19 integration: multi-agent collaboration over the real sidecar HTTP API."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService

REPO = Path(__file__).resolve().parents[2]
DB_NAME = "researchforge.db"


class Sidecar:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.state = root / "sidecar"
        self.workspaces = root / "workspaces"
        self.projects = root / "projects"
        for path in (self.state, self.workspaces, self.projects):
            path.mkdir(parents=True, exist_ok=True)
        self.token = "c" * 40
        env = dict(os.environ)
        env.update(
            {
                "RF_SIDECAR_TOKEN": self.token,
                "PYTHONPATH": str(REPO),
                "PYTHONIOENCODING": "utf-8",
                "OPENHANDS_SUPPRESS_BANNER": "1",
            }
        )
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar.server",
                "--state-dir",
                str(self.state),
                "--workspaces",
                str(self.workspaces),
                "--projects-root",
                str(self.projects),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=str(REPO),
        )
        line = self.process.stdout.readline() if self.process.stdout else ""
        try:
            ticket = json.loads(line)
        except json.JSONDecodeError as error:  # pragma: no cover
            stderr = self.process.stderr.read() if self.process.stderr else ""
            raise AssertionError(f"sidecar did not start: {line!r} {stderr}") from error
        self.port = int(ticket["port"])

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self.process.kill()

    def call(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method
        )
        request.add_header("X-RF-Token", self.token)
        request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))


@pytest.fixture()
def sidecar(scratch):
    instance = Sidecar(scratch / "run19")
    try:
        yield instance
    finally:
        instance.close()


def _project(sidecar: Sidecar) -> str:
    status, payload = sidecar.call("POST", "/v1/projects", {"name": "RC19 协作"})
    assert status == 200, payload
    return payload["project"]["project_id"]


def _seed_graph(sidecar: Sidecar, project_id: str) -> None:
    store = Store(sidecar.state / DB_NAME)
    try:
        graph = EvidenceGraphService(store)
        claim = graph.create_claim(
            project_id, "The catalyst increases the reaction rate by 25 percent."
        )
        source = graph.create_source(project_id, "pdf", title="Paper", doi="10.9/x")
        evidence = graph.create_evidence(
            project_id, "The catalyst increases the reaction rate by 25 percent."
        )
        locator = graph.create_locator(
            project_id, source["source_id"], "page", page=4
        )
        graph.link_evidence_source(
            project_id, evidence["evidence_id"], source["source_id"]
        )
        graph.link_evidence_locator(
            project_id, evidence["evidence_id"], locator["locator_id"]
        )
        graph.link_claim_evidence(
            project_id, claim["claim_id"], evidence["evidence_id"], "support"
        )
    finally:
        store.close()


def test_collaboration_review_persists_tasks_and_report(sidecar):
    project_id = _project(sidecar)
    _seed_graph(sidecar, project_id)
    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/collaboration/review",
        {"paperRef": "paper.md", "createdBy": "tester"},
    )
    assert status == 200, payload
    run = payload["run"]
    assert run["state"] == "completed"
    assert run["reviewerCount"] == 4
    assert run["failedTasks"] == 0
    assert run["reviewRunId"]
    assert len(payload["tasks"]) == 4
    assert {task["state"] for task in payload["tasks"]} == {"completed"}
    assert payload["review"]["runId"] == run["reviewRunId"]
    assert payload["review"]["findingCount"] == len(payload["review"]["findings"])

    status, listed = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/collaboration/runs"
    )
    assert status == 200, listed
    assert run["runId"] in {item["runId"] for item in listed["runs"]}

    status, detail = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/collaboration/runs/{run['runId']}"
    )
    assert status == 200, detail
    assert detail["run"]["runId"] == run["runId"]
    assert len(detail["tasks"]) == 4
    assert detail["review"]["runId"] == run["reviewRunId"]


def test_role_subset_is_honored(sidecar):
    project_id = _project(sidecar)
    _seed_graph(sidecar, project_id)
    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/collaboration/review",
        {"roles": ["literature-reviewer", "data-reviewer"]},
    )
    assert status == 200, payload
    assert payload["run"]["reviewerCount"] == 2
    assert {task["role"] for task in payload["tasks"]} == {
        "literature-reviewer",
        "data-reviewer",
    }


def test_unknown_role_is_not_a_success(sidecar):
    project_id = _project(sidecar)
    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/collaboration/review",
        {"roles": ["nope"]},
    )
    assert status != 200 and "error" in payload


def test_unknown_project_and_run_are_not_fake_success(sidecar):
    status, payload = sidecar.call(
        "POST", "/v1/thesis/prj_missing/collaboration/review", {}
    )
    assert status != 200 and "error" in payload

    project_id = _project(sidecar)
    status, payload = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/collaboration/runs/col_missing"
    )
    assert status != 200 and "error" in payload

