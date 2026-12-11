"""Crash recovery, event ordering under concurrency, SSE resume and artifacts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from runtime.harness.artifacts import verify_artifacts  # noqa: E402
from runtime.sidecar.store import Store  # noqa: E402


def _spawn(scratch: Path, extra: list[str] | None = None):
    env = os.environ.copy()
    env["RF_SIDECAR_TOKEN"] = "f" * 40
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "runtime.sidecar",
            "--workspaces",
            str(REPO / "workspaces"),
            "--state-dir",
            str(scratch / "state"),
            "--port",
            "0",
            "--projects-root",
            str(scratch / "projects"),
            *(extra or []),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(REPO),
    )
    ready = json.loads(proc.stdout.readline())
    return proc, ready["port"]


def _call(port: int, method: str, path: str, body=None, token: str = "f" * 40):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-RF-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, json.loads(response.read().decode() or "{}")


def test_a_run_left_running_by_a_crash_becomes_interrupted(scratch) -> None:
    state = Path(scratch) / "state"
    store = Store(state / "researchforge.db")
    project = store.add_project("crashy", str(Path(scratch) / "projects" / "crashy"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)
    task = store.add_task(project["project_id"], "long job")
    store.add_run(task["task_id"], 1, "python -c \"import time; time.sleep(99)\"", project["root"], state="running")
    store.set_task_state(task["task_id"], "running")
    store.close()

    proc, port = _spawn(Path(scratch))
    try:
        status, payload = _call(port, "GET", f"/v1/tasks/{task['task_id']}")
        assert status == 200, payload
        assert payload["task"]["state"] == "interrupted"
        runs = payload.get("runs") or payload.get("task", {}).get("runs") or []
        assert runs and runs[0]["state"] == "interrupted"
    finally:
        proc.terminate()
        proc.wait(timeout=10)

    # a second start must still report the interrupted state and keep an audit trail
    second, second_port = _spawn(Path(scratch))
    try:
        status, payload = _call(second_port, "GET", f"/v1/tasks/{task['task_id']}")
        assert status == 200 and payload["task"]["state"] == "interrupted"
        status, audit = _call(second_port, "GET", "/v1/audit?limit=20")
        actions = [entry["action"] for entry in audit.get("entries", audit.get("audit", []))]
        assert "crash_recovery" in actions
    finally:
        second.terminate()
        second.wait(timeout=10)


def test_events_stay_ordered_and_gapless_under_concurrency(scratch) -> None:
    store = Store(Path(scratch) / "state" / "researchforge.db")
    project = store.add_project("threads", str(Path(scratch) / "projects" / "threads"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)
    task = store.add_task(project["project_id"], "fan in")

    errors: list[str] = []

    def worker(index: int) -> None:
        try:
            rows = [
                {
                    "task_id": task["task_id"],
                    "run_id": "",
                    "seq": 0,
                    "type": "runtime.log",
                    "payload": {"worker": index, "n": n},
                }
                for n in range(25)
            ]
            store.append_events(rows)
        except Exception as error:  # pragma: no cover - surfaced through errors  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            errors.append(f"{type(error).__name__}: {error}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    events = store.events_page(task["task_id"], "", 0, 10000)
    assert len(events) == 200
    assert [event["seq"] for event in events] == list(range(1, 201))
    store.close()


def test_sse_resume_returns_only_new_events(scratch) -> None:
    proc, port = _spawn(Path(scratch))
    try:
        _, payload = _call(port, "POST", "/v1/projects", {"name": "stream"})
        project = payload["project"]
        script = Path(project["root"]) / "ok.py"
        script.write_text("print(2)", encoding="utf-8")
        status, payload = _call(
            port,
            "POST",
            "/v1/runs",
            {
                "projectId": project["project_id"],
                "title": "resume",
                "argv": ["python", "ok.py"],
                "approvalMode": "auto",
                "timeoutSeconds": 30,
            },
        )
        assert status == 200, payload
        task_id = payload["taskId"]
        deadline = time.time() + 30
        events = []
        while time.time() < deadline:
            _, page = _call(port, "GET", f"/v1/tasks/{task_id}/events")
            events = page["events"]
            if events and events[-1]["type"] in ("task.completed", "task.failed"):
                break
            time.sleep(0.2)
        assert events[-1]["type"] == "task.completed"
        cut = events[2]["seq"]
        _, resumed = _call(port, "GET", f"/v1/tasks/{task_id}/events?since={cut}")
        assert [event["seq"] for event in resumed["events"]] == [event["seq"] for event in events if event["seq"] > cut]
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_artifact_verification_detects_tampering(scratch) -> None:
    store = Store(Path(scratch) / "state" / "researchforge.db")
    project = store.add_project("artifacts", str(Path(scratch) / "projects" / "artifacts"))
    root = Path(project["root"])
    root.mkdir(parents=True, exist_ok=True)
    target = root / "dataset.csv"
    target.write_text("a,b\n1,2\n", encoding="utf-8")
    task = store.add_task(project["project_id"], "write csv")
    run = store.add_run(task["task_id"], 1, "python -c pass", str(root), state="completed")
    store.upsert_artifact(project["project_id"], "dataset.csv", sha256="0" * 64, size_bytes=8, mime="text/csv", task_id=task["task_id"], run_id=run["run_id"])
    # the stored hash does not match the bytes on disk -> drift must be reported
    report = verify_artifacts(store, project["project_id"])
    assert report["ok"] is False
    assert report["mismatched"] and report["mismatched"][0]["path"].endswith("dataset.csv")

    import hashlib

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    store.upsert_artifact(project["project_id"], "dataset.csv", sha256=digest, size_bytes=target.stat().st_size, mime="text/csv", task_id=task["task_id"], run_id=run["run_id"])
    assert verify_artifacts(store, project["project_id"])["ok"] is True

    target.unlink()
    report = verify_artifacts(store, project["project_id"])
    assert report["ok"] is False and report["missing"]
    store.close()


def test_a_project_cannot_read_another_projects_artifacts(scratch) -> None:
    proc, port = _spawn(Path(scratch))
    try:
        _, first = _call(port, "POST", "/v1/projects", {"name": "one"})
        _, second = _call(port, "POST", "/v1/projects", {"name": "two"})
        status, payload = _call(port, "GET", f"/v1/projects/{second['project']['project_id']}/artifacts")
        assert status == 200 and payload["checked"] == 0
        status, payload = _call(port, "GET", f"/v1/projects/{first['project']['project_id']}/artifacts")
        assert status == 200 and payload["projectId"] == first["project"]["project_id"]
    finally:
        proc.terminate()
        proc.wait(timeout=10)
