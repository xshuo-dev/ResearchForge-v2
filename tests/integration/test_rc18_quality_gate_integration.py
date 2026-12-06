"""RC18 integration: the thesis quality gate over the real sidecar HTTP API."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


class Sidecar:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.state = root / "sidecar"
        self.workspaces = root / "workspaces"
        self.projects = root / "projects"
        for path in (self.state, self.workspaces, self.projects):
            path.mkdir(parents=True, exist_ok=True)
        self.token = "q" * 40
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
    instance = Sidecar(scratch / "run18")
    try:
        yield instance
    finally:
        instance.close()


def _make_thesis(sidecar: Sidecar) -> str:
    status, payload = sidecar.call("POST", "/v1/projects", {"name": "RC18 论文"})
    assert status == 200, payload
    project_id = payload["project"]["project_id"]
    status, payload = sidecar.call(
        "POST",
        "/v1/thesis",
        {"projectId": project_id, "title": "质量门禁集成测试", "degree": "undergraduate"},
    )
    assert status == 200, payload
    return project_id


def test_gate_blocks_or_revises_an_empty_draft(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call("POST", f"/v1/thesis/{project_id}/quality-gate", {})
    assert status == 200, payload
    gate = payload["gate"]
    assert gate["verdict"] == "NEEDS_REVISION"
    codes = {reason["code"] for reason in gate["reasons"]}
    assert "no_claims" in codes and "empty_chapters" in codes
    assert gate["chapterSummary"]["empty"] > 0


def test_gate_runs_are_listed_and_fetched(sidecar):
    project_id = _make_thesis(sidecar)
    first_status, first = sidecar.call("POST", f"/v1/thesis/{project_id}/quality-gate", {})
    assert first_status == 200, first
    second_status, second = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/quality-gate",
        {"requireVerifiedCitations": True},
    )
    assert second_status == 200, second
    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}/quality-gate/runs")
    assert status == 200
    ids = [run["runId"] for run in payload["runs"]]
    assert first["gate"]["runId"] in ids and second["gate"]["runId"] in ids

    status, payload = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/quality-gate/runs/{first['gate']['runId']}"
    )
    assert status == 200 and payload["run"]["verdict"] == "NEEDS_REVISION"


def test_unknown_gate_run_is_not_fake_success(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/quality-gate/runs/qg_missing"
    )
    assert status != 200 and "error" in payload


def test_gate_requires_a_thesis_workspace(sidecar):
    status, payload = sidecar.call("POST", "/v1/projects", {"name": "无论文"})
    assert status == 200, payload
    project_id = payload["project"]["project_id"]
    status, payload = sidecar.call("POST", f"/v1/thesis/{project_id}/quality-gate", {})
    assert status != 200 and "error" in payload
