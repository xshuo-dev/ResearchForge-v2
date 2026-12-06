"""RC20 integration: the end-to-end research loop over the real sidecar HTTP API."""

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
from runtime.thesis.service import ThesisService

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
        self.token = "l" * 40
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
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))


@pytest.fixture()
def sidecar(scratch):
    instance = Sidecar(scratch / "run20")
    try:
        yield instance
    finally:
        instance.close()


def _make_thesis(sidecar: Sidecar) -> tuple[str, dict]:
    status, payload = sidecar.call("POST", "/v1/projects", {"name": "RC20 闭环"})
    assert status == 200, payload
    project_id = payload["project"]["project_id"]
    status, payload = sidecar.call(
        "POST",
        "/v1/thesis",
        {"projectId": project_id, "title": "端到端闭环", "degree": "postgraduate"},
    )
    assert status == 200, payload
    return project_id, payload


def _seed_full(sidecar: Sidecar, project_id: str, workspace: dict) -> None:
    store = Store(sidecar.state / DB_NAME)
    try:
        thesis = ThesisService(store)
        graph = EvidenceGraphService(store)
        store.save_thesis_document(
            project_id,
            "work",
            "w1",
            {"title": "Real paper", "doi": "10.1000/real", "verification": "verified"},
        )
        store.add_search_record(
            project_id, "s1", query="catalyst", providers=["crossref"], result_count=1
        )
        claim = graph.create_claim(
            project_id, "The catalyst increases the reaction rate by 25 percent."
        )
        source = graph.create_source(
            project_id, "pdf", title="Paper", doi="10.1000/real"
        )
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
        store.conn.execute(
            "INSERT INTO study_designs (design_id, project_id, title, kind, created_at)"
            " VALUES (?,?,?,?,?)",
            ("dsg_1", project_id, "Quasi-experiment", "experimental", "2026-12-01T00:00:00Z"),
        )
        store.conn.execute(
            "INSERT INTO analysis_datasets"
            " (dataset_id, project_id, name, kind, path, sha256, rows_count, columns_json, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("dset_1", project_id, "runs.csv", "csv", "runs.csv", "a" * 64, 10, "[]", "2026-12-01T00:00:00Z"),
        )
        store.conn.execute(
            "INSERT INTO analysis_runs"
            " (run_id, project_id, dataset_id, code, code_sha256, status, result_json,"
            "  stdout, stderr, elapsed_ms, reproducibility_key, runner_version, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("arun_1", project_id, "dset_1", "print(1)", "b" * 64, "completed", "{}", "1", "", 5, "k", "1", "2026-12-01T00:00:00Z"),
        )
        store.conn.commit()
        thesis.add_claim(
            project_id,
            {
                "text": "The catalyst increases the reaction rate by 25 percent.",
                "sources": [
                    {
                        "sourceId": source["source_id"],
                        "kind": "pdf",
                        "locator": "p.4",
                        "page": 4,
                        "quote": "increases the reaction rate by 25 percent",
                    }
                ],
            },
        )
        for chapter in workspace["chapters"]:
            thesis.update_chapter(
                project_id,
                chapter["chapterId"],
                "本研究的正文内容，包含真实证据与引用。",
            )
    finally:
        store.close()


def test_full_research_loop_over_http(sidecar):
    project_id, workspace = _make_thesis(sidecar)
    _seed_full(sidecar, project_id, workspace)

    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/research-loop",
        {"topic": "catalyst", "paperRef": "paper.md", "format": "docx"},
    )
    assert status == 200, payload
    run = payload["run"]
    assert run["state"] == "completed", [
        (step["name"], step["state"], step["error"]) for step in payload["steps"]
    ]
    assert run["stepCount"] == 8
    assert run["completedSteps"] == 8
    assert len(payload["steps"]) == 8

    delivery = next(step for step in payload["steps"] if step["name"] == "delivery")
    path = Path(delivery["detail"]["path"])
    assert path.is_file() and path.stat().st_size > 0
    assert delivery["detail"]["sha256"]

    status, listed = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/research-loop/runs"
    )
    assert status == 200, listed
    assert run["runId"] in {item["runId"] for item in listed["runs"]}

    status, detail = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/research-loop/runs/{run['runId']}"
    )
    assert status == 200, detail
    assert detail["run"]["runId"] == run["runId"]
    assert len(detail["steps"]) == 8


def test_blocked_loop_reports_partial_and_resumes(sidecar):
    project_id, _ = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/research-loop", {}
    )
    assert status == 200, payload
    run = payload["run"]
    assert run["state"] == "partial"
    steps = {step["name"]: step for step in payload["steps"]}
    assert steps["literature"]["state"] == "blocked"
    assert steps["delivery"]["state"] == "blocked"

    store = Store(sidecar.state / DB_NAME)
    try:
        store.save_thesis_document(
            project_id, "work", "w1", {"title": "Later paper", "doi": "10.1/x"}
        )
    finally:
        store.close()

    status, resumed = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/research-loop/runs/{run['runId']}/resume",
        {},
    )
    assert status == 200, resumed
    steps = {step["name"]: step for step in resumed["steps"]}
    assert steps["literature"]["state"] == "completed"
    assert resumed["run"]["state"] == "partial"


def test_unknown_project_is_not_fake_success(sidecar):
    status, payload = sidecar.call(
        "POST", "/v1/thesis/prj_missing/research-loop", {}
    )
    assert status != 200 and "error" in payload

