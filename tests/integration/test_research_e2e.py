"""End-to-end research run through the real sidecar (P4-14).

The test starts the actual sidecar process, creates a project, writes a real
dataset inside it, starts a staged workflow, waits for the review interrupt,
resumes it with an approval, and then checks the artifacts on disk. Literature is
switched off (``RF_RESEARCH_LITERATURE=off``) so the run does not depend on a
third-party API; everything else is the production path.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import time
from pathlib import Path

import pytest

from tests.support.sidecar import Sidecar


def _write_dataset(path: Path, rows: int = 80) -> Path:
    rng = random.Random(20261107)
    lines = ["sample_id,x,y,group"]
    for index in range(rows):
        group = "control" if index % 2 == 0 else "treatment"
        x = round(rng.uniform(-3, 3), 6)
        y = round(1.5 * x + (0.0 if group == "control" else 2.0) + rng.gauss(0, 0.4), 6)
        lines.append(f"{index},{x},{y},{group}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture()
def sidecar(scratch_session):
    with Sidecar(scratch_session / "state", scratch_session / "projects", {"RF_RESEARCH_LITERATURE": "off"}) as service:
        yield service


def test_research_run_pauses_for_review_then_writes_a_real_report(sidecar):
    status, project = sidecar.call("POST", "/v1/projects", {"name": "research e2e"})
    assert status == 200
    project_id = project["project"]["project_id"]
    root = Path(project["project"]["root"])
    dataset = _write_dataset(root / "dataset.csv")

    status, started = sidecar.call(
        "POST",
        "/v1/research/runs",
        {"projectId": project_id, "title": "effect of x on y", "degree": "undergraduate", "dataset": "dataset.csv"},
    )
    assert status == 200, started
    run = started["run"]
    run_id = run["runId"]
    assert run["waiting"] is True
    assert run["next"] == ["review"]
    assert run["request"]["question"].startswith("approve")
    assert run["metrics"]["n_control"] == 40

    status, pending = sidecar.call("GET", f"/v1/research/runs/{run_id}")
    assert status == 200 and pending["run"]["waiting"] is True

    status, resumed = sidecar.call("POST", f"/v1/research/runs/{run_id}/resume", {"decision": "approve"})
    assert status == 200, resumed
    final = resumed["run"]
    assert final["waiting"] is False
    assert final["decision"] == "approved"
    report = Path(final["reportPath"])
    assert report.is_file(), final["reportPath"]
    text = report.read_text(encoding="utf-8")
    assert "## Measured results" in text
    # the numbers in the report must equal the measured ones
    assert f"mean_control = {final['metrics']['mean_control']:.6f}" in text
    assert "n_control = 40" in text

    artifacts = [Path(item) for item in final["artifacts"]]
    assert report in artifacts
    png = [item for item in artifacts if item.suffix == ".png"]
    assert png and png[0].read_bytes().startswith(b"\x89PNG")

    status, listed = sidecar.call("GET", "/v1/research/runs")
    assert status == 200
    assert any(item["runId"] == run_id for item in listed["runs"])


def test_research_rejects_a_dataset_outside_the_project(sidecar):
    status, project = sidecar.call("POST", "/v1/projects", {"name": "research guard"})
    project_id = project["project"]["project_id"]
    root = Path(project["project"]["root"])
    _write_dataset(root / "dataset.csv")
    status, body = sidecar.call(
        "POST",
        "/v1/research/runs",
        {"projectId": project_id, "title": "t", "degree": "undergraduate", "dataset": "../escape.csv"},
    )
    assert status == 400
    assert "refused" in body["error"] or "not found" in body["error"]


def test_supervised_command_is_killed_with_its_children(sidecar):
    status, project = sidecar.call("POST", "/v1/projects", {"name": "command supervision"})
    project_id = project["project"]["project_id"]
    root = Path(project["project"]["root"])
    script = root / "slow.py"
    script.write_text(
        "import subprocess, sys, time, pathlib\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
        "pathlib.Path('pids.json').write_text(str(child.pid), encoding='utf-8')\n"
        "time.sleep(600)\n",
        encoding="utf-8",
    )

    import threading

    box = {}
    thread = threading.Thread(target=lambda: box.update(result=sidecar.call("POST", "/v1/research/commands", {"projectId": project_id, "argv": ["python", "slow.py"], "timeoutSeconds": 300})))
    thread.start()

    pids_file = root / "pids.json"
    deadline = time.time() + 60
    while time.time() < deadline and not pids_file.is_file():
        time.sleep(0.2)
    assert pids_file.is_file(), "the supervised command never started its child"

    status, listing = sidecar.call("GET", "/v1/research/commands")
    assert status == 200 and listing["commands"], listing
    run_id = listing["commands"][-1]["runId"]
    status, cancelled = sidecar.call("POST", f"/v1/research/commands/{run_id}/cancel", {})
    assert status == 200, cancelled
    assert cancelled["command"]["survivors"] == []

    thread.join(timeout=120)
    assert not thread.is_alive()
    child_pid = int(pids_file.read_text(encoding="utf-8").strip())
    import psutil

    assert not psutil.pid_exists(child_pid) or psutil.Process(child_pid).status() == psutil.STATUS_ZOMBIE
