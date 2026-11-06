"""P1-03: one project can never reach another project, and paths cannot escape.

The path policy is a *policy*, not an OS sandbox: a python child started by a
task can still read whatever the current user can read. These tests only prove
what the sidecar itself will and will not do.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


class Sidecar:
    def __init__(self, scratch) -> None:
        self.token = "d" * 40
        self.state = Path(scratch) / "state"
        self.projects = Path(scratch) / "projects"
        env = os.environ.copy()
        env["RF_SIDECAR_TOKEN"] = self.token
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar",
                "--workspaces",
                str(REPO / "workspaces"),
                "--state-dir",
                str(self.state),
                "--port",
                "0",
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
        self.port = json.loads(self.proc.stdout.readline())["port"]

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read().decode() or "{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode() or "{}")

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


@pytest.fixture()
def sidecar(scratch):
    server = Sidecar(scratch)
    try:
        yield server
    finally:
        server.close()


def _project(server: Sidecar, name: str) -> dict:
    status, payload = server.call("POST", "/v1/projects", {"name": name})
    assert status == 200, payload
    return payload["project"]


def test_projects_get_separate_directories(sidecar) -> None:
    first = _project(sidecar, "alpha")
    second = _project(sidecar, "beta")
    assert first["root"] != second["root"]
    assert Path(first["root"]).is_dir() and Path(second["root"]).is_dir()
    assert Path(first["root"]).parent == Path(second["root"]).parent


def test_a_project_can_write_and_read_its_own_files(sidecar) -> None:
    project = _project(sidecar, "alpha")
    status, payload = sidecar.call("POST", f"/v1/projects/{project['project_id']}/file", {"rel": "notes/a.txt", "text": "hello"})
    assert status == 200, payload
    status, payload = sidecar.call("GET", f"/v1/projects/{project['project_id']}/file?rel=notes/a.txt")
    assert status == 200 and "hello" in payload["text"]


@pytest.mark.parametrize(
    "escape",
    [
        "../beta/x.txt",
        "..\\beta\\x.txt",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "C:Windows\\win.ini",
        "\\\\localhost\\C$\\Windows\\win.ini",
        "notes/../../beta/x.txt",
    ],
)
def test_cross_project_and_absolute_paths_are_refused(sidecar, escape) -> None:
    project = _project(sidecar, "alpha")
    path = f"/v1/projects/{project['project_id']}/file?rel={escape}"
    status, payload = sidecar.call("GET", path)
    assert status == 400, (escape, status, payload)
    assert "error" in payload


def test_writing_outside_the_project_is_refused(sidecar) -> None:
    alpha = _project(sidecar, "alpha")
    beta = _project(sidecar, "beta")
    target = Path(beta["root"]) / "stolen.txt"
    status, _ = sidecar.call(
        "POST",
        f"/v1/projects/{alpha['project_id']}/file",
        {"rel": f"../{Path(beta['root']).name}/stolen.txt", "text": "x"},
    )
    assert status == 400
    assert not target.exists()


def test_deleting_another_projects_file_is_refused(sidecar) -> None:
    alpha = _project(sidecar, "alpha")
    beta = _project(sidecar, "beta")
    victim = Path(beta["root"]) / "keep.txt"
    victim.write_text("keep", encoding="utf-8")
    status, _ = sidecar.call("DELETE", f"/v1/projects/{alpha['project_id']}/file?rel=../{Path(beta['root']).name}/keep.txt")
    assert status == 400
    assert victim.exists()


def test_a_project_can_delete_its_own_file(sidecar) -> None:
    project = _project(sidecar, "alpha")
    sidecar.call("POST", f"/v1/projects/{project['project_id']}/file", {"rel": "gone.txt", "text": "x"})
    status, payload = sidecar.call("DELETE", f"/v1/projects/{project['project_id']}/file?rel=gone.txt")
    assert status == 200, payload
    assert not (Path(project["root"]) / "gone.txt").exists()


def test_unknown_project_id_is_refused(sidecar) -> None:
    status, payload = sidecar.call("GET", "/v1/projects/prj_doesnotexist/file?rel=a.txt")
    assert status == 400 and "error" in payload


def test_listing_is_scoped_to_one_project(sidecar) -> None:
    alpha = _project(sidecar, "alpha")
    beta = _project(sidecar, "beta")
    sidecar.call("POST", f"/v1/projects/{alpha['project_id']}/file", {"rel": "a.txt", "text": "a"})
    sidecar.call("POST", f"/v1/projects/{beta['project_id']}/file", {"rel": "b.txt", "text": "b"})
    status, payload = sidecar.call("GET", f"/v1/projects/{alpha['project_id']}/files")
    names = [entry["rel"] for entry in payload["files"]]
    assert status == 200 and names == ["a.txt"]


def test_a_junction_inside_a_project_cannot_escape_it(sidecar) -> None:
    alpha = _project(sidecar, "alpha")
    beta = _project(sidecar, "beta")
    (Path(beta["root"]) / "secret.txt").write_text("secret", encoding="utf-8")
    link = Path(alpha["root"]) / "sneaky"
    try:
        os.symlink(Path(beta["root"]), link, target_is_directory=True)
    except (OSError, NotImplementedError) as error:  # no developer mode / privileges
        pytest.skip(f"this machine cannot create a junction: {error}")
    status, payload = sidecar.call("GET", f"/v1/projects/{alpha['project_id']}/file?rel=sneaky/secret.txt")
    assert status == 400, payload
    assert "escape" in payload["error"].lower() or "outside" in payload["error"].lower()


def test_tasks_are_listed_per_project(sidecar, scratch) -> None:
    alpha = _project(sidecar, "alpha")
    beta = _project(sidecar, "beta")
    script = Path(alpha["root"]) / "ok.py"
    script.write_text("print(1)", encoding="utf-8")
    status, payload = sidecar.call(
        "POST",
        "/v1/runs",
        {"projectId": alpha["project_id"], "title": "alpha run", "argv": ["python", "ok.py"], "approvalMode": "auto", "timeoutSeconds": 30},
    )
    assert status == 200, payload
    deadline = time.time() + 30
    while time.time() < deadline:
        _, alpha_tasks = sidecar.call("GET", f"/v1/tasks?project={alpha['project_id']}")
        if alpha_tasks["tasks"] and alpha_tasks["tasks"][0]["state"] == "completed":
            break
        time.sleep(0.2)
    _, beta_tasks = sidecar.call("GET", f"/v1/tasks?project={beta['project_id']}")
    assert [task["title"] for task in alpha_tasks["tasks"]] == ["alpha run"]
    assert beta_tasks["tasks"] == []
