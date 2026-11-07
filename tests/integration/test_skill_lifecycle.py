"""P2-06/P2-07: install, enable, read, gate a script, disable and uninstall a real skill.

Everything runs against the packaged built-in skill and a real sidecar process: the
archive is the one produced by ``scripts/build_builtin_skills.py``, the bytes on disk are
hashed, and the script that finally runs is the same file the operator approved.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILL_ID = "skill.literature-review"
SCRIPT = "scripts/collect_sources.py"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Sidecar:
    def __init__(self, state_dir: Path, projects_root: Path) -> None:
        self.state_dir = state_dir
        self.projects_root = projects_root
        self.port = _free_port()
        self.token = "t" * 40
        self.proc = None
        self.start()

    def start(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO)
        env["PYTHONIOENCODING"] = "utf-8"
        env["RF_SIDECAR_TOKEN"] = self.token
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar",
                "--state-dir",
                str(self.state_dir),
                "--workspaces",
                str(self.state_dir / "workspaces"),
                "--projects-root",
                str(self.projects_root),
                "--port",
                str(self.port),
            ],
            env=env,
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        line = self.proc.stdout.readline() if self.proc.stdout else ""
        if not line.strip().startswith("{"):
            self.proc.kill()
            raise RuntimeError(f"sidecar did not start: {line!r}")

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def stop(self) -> None:
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    server = Sidecar(state, projects)
    try:
        yield server
    finally:
        server.stop()


def _wait_for(predicate, timeout=20.0, interval=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"condition not met within {timeout}s")


def test_skill_full_lifecycle(sidecar: Sidecar) -> None:
    status, listing = sidecar.call("GET", "/v1/extensions")
    assert status == 200
    builtin = listing["builtins"][0]
    assert builtin["name"] == "literature-review"
    assert builtin["installed"] is False
    assert len(builtin["sha256"]) == 64

    status, installed = sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})
    assert status == 200, installed
    record = installed["extension"]
    assert record["extension_id"] == SKILL_ID
    assert record["state"] == "installed"
    assert (sidecar.state_dir / "skills" / SKILL_ID / "SKILL.md").is_file()

    status, listing = sidecar.call("GET", "/v1/extensions")
    assert listing["registry"]["counts"]["skills"] == 1
    assert listing["builtins"][0]["installed"] is True

    status, skills = sidecar.call("GET", "/v1/skills")
    summary = skills["skills"][0]
    assert summary["id"] == SKILL_ID
    assert summary["enabled"] is False
    assert summary["instructionsLoaded"] is False
    assert SCRIPT in summary["scripts"]

    status, refused = sidecar.call("GET", f"/v1/skills/{SKILL_ID}/instructions")
    assert status == 409, refused
    assert "enable" in refused["error"]

    status, enabled = sidecar.call("POST", f"/v1/extensions/{SKILL_ID}/state", {"state": "enabled"})
    assert status == 200 and enabled["extension"]["state"] == "enabled"

    status, body = sidecar.call("GET", f"/v1/skills/{SKILL_ID}/instructions")
    assert status == 200
    assert body["characters"] > 500
    assert "# Literature review" in body["instructions"]

    status, disabled = sidecar.call("POST", f"/v1/extensions/{SKILL_ID}/state", {"state": "disabled"})
    assert status == 200 and disabled["extension"]["state"] == "disabled"

    status, removed = sidecar.call("DELETE", f"/v1/extensions/{SKILL_ID}")
    assert status == 200 and removed["removed"] is True
    assert not (sidecar.state_dir / "skills" / SKILL_ID).exists()

    status, listing = sidecar.call("GET", "/v1/extensions")
    assert listing["registry"]["counts"]["skills"] == 0


def test_skill_script_needs_its_own_approval(sidecar: Sidecar) -> None:
    sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})
    sidecar.call("POST", f"/v1/extensions/{SKILL_ID}/state", {"state": "enabled"})
    status, project = sidecar.call("POST", "/v1/projects", {"name": "script project"})
    project_id = project["project"]["project_id"]
    root = Path(project["project"]["root"])
    (root / "paper-a.md").write_text("# Paper A\n", encoding="utf-8")
    (root / "paper-b.pdf").write_bytes(b"%PDF-1.4\n")

    status, requested = sidecar.call("POST", f"/v1/skills/{SKILL_ID}/script", {"rel": SCRIPT})
    assert status == 202, requested
    approval_id = requested["approval"]["approval_id"]
    assert requested["approval"]["decision"] == "pending"

    status, blocked = sidecar.call(
        "POST",
        f"/v1/skills/{SKILL_ID}/script/run",
        {"rel": SCRIPT, "approvalId": approval_id, "projectId": project_id},
    )
    assert status == 400, blocked
    assert "not been approved" in blocked["error"]
    assert not (root / "sources.csv").exists()

    status, decided = sidecar.call("POST", f"/v1/approvals/{approval_id}", {"decision": "approve"})
    assert status == 200, decided

    status, ran = sidecar.call(
        "POST",
        f"/v1/skills/{SKILL_ID}/script/run",
        {"rel": SCRIPT, "approvalId": approval_id, "projectId": project_id},
    )
    assert status == 200, ran
    assert ran["exitCode"] == 0
    assert "indexed 2 file(s)" in ran["stdout"]
    written = (root / "sources.csv").read_text(encoding="utf-8")
    assert written.splitlines()[0] == "file,kind,bytes,modified,note"
    assert "paper-a.md" in written and "paper-b.pdf" in written
    # The script ran in the project, never inside the skill package.
    assert not (sidecar.state_dir / "skills" / SKILL_ID / "sources.csv").exists()


def test_undeclared_script_is_refused(sidecar: Sidecar) -> None:
    sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})

    status, refused = sidecar.call("POST", f"/v1/skills/{SKILL_ID}/script", {"rel": "scripts/other.py"})
    assert status == 400
    assert "not a declared script" in refused["error"]


def test_install_is_idempotent_across_restarts(sidecar: Sidecar) -> None:
    sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})
    sidecar.stop()
    sidecar.start()

    status, listing = sidecar.call("GET", "/v1/extensions")
    assert status == 200
    assert listing["registry"]["counts"]["skills"] == 1
    assert listing["builtins"][0]["state"] == "installed"

    status, again = sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})
    assert status == 200 and again["extension"]["hash"] == listing["registry"]["skills"][0]["sha256"]
