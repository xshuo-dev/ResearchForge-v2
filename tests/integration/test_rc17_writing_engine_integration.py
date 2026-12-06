"""RC17 integration: thesis writing engine over the real sidecar HTTP API.

Real HTTP + real SQLite + real reportlab PDF bytes. No model call is made here: the writing
routes that need a provider are exercised only for their error contract (unknown chapter /
unknown version), so nothing is simulated and no fake generation is reported as success.
"""

from __future__ import annotations

import hashlib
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
        self.token = "r" * 40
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
        except json.JSONDecodeError as error:  # pragma: no cover - startup failure path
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
    instance = Sidecar(scratch / "run17")
    try:
        yield instance
    finally:
        instance.close()


def _make_thesis(sidecar: Sidecar) -> str:
    status, payload = sidecar.call("POST", "/v1/projects", {"name": "RC17 论文"})
    assert status == 200, payload
    project_id = payload["project"]["project_id"]
    status, payload = sidecar.call(
        "POST",
        "/v1/thesis",
        {
            "projectId": project_id,
            "title": "证据链驱动的论文写作",
            "degree": "undergraduate",
        },
    )
    assert status == 200, payload
    return project_id


def test_versions_and_writing_runs_start_empty(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/chapters/ch_intro/versions"
    )
    assert status == 200 and payload["versions"] == []
    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}/writing-runs")
    assert status == 200 and payload["runs"] == []


def test_pdf_export_over_http_produces_real_bytes(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/export", {"stem": "rc17_http", "format": "pdf"}
    )
    assert status == 200, payload
    assert payload["format"] == "pdf"
    assert payload["fallback"] is False
    path = Path(payload["path"])
    assert path.exists() and path.suffix == ".pdf"
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert payload["sha256"] == hashlib.sha256(data).hexdigest()
    assert payload["sha256OnDisk"] == payload["sha256"]


def test_docx_export_still_works(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/export", {"stem": "rc17_docx", "format": "docx"}
    )
    assert status == 200, payload
    assert payload["format"] in {"docx", "markdown"}
    assert Path(payload["path"]).exists()


def test_unknown_export_format_is_rejected(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/export", {"format": "latex"}
    )
    assert status == 400 and "error" in payload


def test_unknown_chapter_version_is_404_not_fake_success(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "GET", f"/v1/thesis/{project_id}/chapters/ch_intro/versions/cv_missing"
    )
    assert status != 200 and "error" in payload


def test_restore_unknown_version_is_rejected(sidecar):
    project_id = _make_thesis(sidecar)
    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/chapters/ch_intro/versions/cv_missing/restore",
    )
    assert status != 200 and "error" in payload
