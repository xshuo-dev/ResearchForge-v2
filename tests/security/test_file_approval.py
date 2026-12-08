"""P1-10: file mutations behind an approval gate, and P1-12 PDF preview.

Every assertion talks to a real sidecar over loopback HTTP; nothing is mocked.
"""

from __future__ import annotations

import base64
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


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Sidecar:
    def __init__(self, state_dir: Path, projects_root: Path) -> None:
        self.port = _free_port()
        self.token = "t" * 40
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO)
        env["PYTHONIOENCODING"] = "utf-8"
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar",
                "--state-dir",
                str(state_dir),
                "--workspaces",
                str(state_dir / "workspaces"),
                "--projects-root",
                str(projects_root),
                "--port",
                str(self.port),
            ],
            env={**env, "RF_SIDECAR_TOKEN": self.token},
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        line = self.proc.stdout.readline() if self.proc.stdout else ""
        ticket = json.loads(line) if line.strip().startswith("{") else {}
        if not ticket.get("ready"):
            self.proc.kill()
            raise RuntimeError(f"sidecar did not start: {line!r} {self.proc.stderr.read() if self.proc.stderr else ''}")

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    server = Sidecar(state, projects)
    try:
        yield server
    finally:
        server.stop()


def _project(server: Sidecar, name: str = "Approval project") -> tuple[str, Path]:
    status, body = server.call("POST", "/v1/projects", {"name": name})
    assert status == 200, body
    project = body["project"]
    return project["project_id"], Path(project["root"])


def test_write_waits_for_approval_and_has_no_side_effect(sidecar):
    project_id, root = _project(sidecar)
    status, body = sidecar.call("PUT", "/v1/settings", {"key": "files.approvalMode", "value": "always"})
    assert status == 200 and body["value"] == "always"

    status, body = sidecar.call("POST", f"/v1/projects/{project_id}/file", {"rel": "notes.md", "text": "hello"})
    assert status == 202, body
    assert body["status"] == "pending"
    approval_id = body["approvalId"]
    # The whole point: nothing was written before consent.
    assert not (root / "notes.md").exists()

    status, body = sidecar.call("GET", "/v1/approvals")
    assert status == 200
    pending = [item for item in body["approvals"] if item["approval_id"] == approval_id]
    assert pending and pending[0]["kind"] == "file_write"
    assert pending[0]["detail"]["rel"] == "notes.md"

    status, body = sidecar.call("POST", f"/v1/approvals/{approval_id}", {"decision": "approve"})
    assert status == 200, body
    assert body["applied"] is True
    assert (root / "notes.md").read_text(encoding="utf-8") == "hello"

    status, again = sidecar.call("POST", f"/v1/approvals/{approval_id}", {"decision": "approve"})
    assert status == 200 and again["applied"] is False and again["reason"] == "already decided"


def test_denied_write_leaves_no_file_behind(sidecar):
    project_id, root = _project(sidecar, "Deny project")
    sidecar.call("PUT", "/v1/settings", {"key": "files.approvalMode", "value": "always"})
    _, body = sidecar.call("POST", f"/v1/projects/{project_id}/file", {"rel": "secret.md", "text": "nope"})
    status, decision = sidecar.call("POST", f"/v1/approvals/{body['approvalId']}", {"decision": "deny", "note": "not this time"})
    assert status == 200 and decision["applied"] is False and decision["reason"] == "denied"
    assert not (root / "secret.md").exists()
    assert list(root.glob("secret*")) == []


def test_delete_and_rename_are_gated_too(sidecar):
    project_id, root = _project(sidecar, "Mutate project")
    target = root / "draft.txt"
    target.write_text("draft", encoding="utf-8")
    sidecar.call("PUT", "/v1/settings", {"key": "files.approvalMode", "value": "always"})

    status, body = sidecar.call("DELETE", f"/v1/projects/{project_id}/file?rel=draft.txt")
    assert status == 202 and body["status"] == "pending"
    assert target.exists(), "a pending delete must not remove the file"
    _, applied = sidecar.call("POST", f"/v1/approvals/{body['approvalId']}", {"decision": "approve"})
    assert applied["applied"] is True and not target.exists()

    (root / "a.txt").write_text("a", encoding="utf-8")
    status, body = sidecar.call("PUT", f"/v1/projects/{project_id}/file", {"rel": "a.txt", "to": "b.txt"})
    assert status == 202, body
    assert (root / "a.txt").exists() and not (root / "b.txt").exists()
    _, applied = sidecar.call("POST", f"/v1/approvals/{body['approvalId']}", {"decision": "approve"})
    assert applied["applied"] is True
    assert (root / "b.txt").read_text(encoding="utf-8") == "a"
    assert not (root / "a.txt").exists()


def test_auto_mode_still_writes_without_an_approval(sidecar):
    project_id, root = _project(sidecar, "Auto project")
    status, body = sidecar.call("POST", f"/v1/projects/{project_id}/file", {"rel": "free.md", "text": "ok"})
    assert status == 200 and body["written"] == "free.md"
    assert (root / "free.md").read_text(encoding="utf-8") == "ok"


def test_pdf_preview_reports_pages_and_text(sidecar):
    project_id, root = _project(sidecar, "Pdf project")
    pdf = _minimal_pdf("ResearchForge PDF preview")
    (root / "paper.pdf").write_bytes(pdf)
    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/file?rel=paper.pdf")
    assert status == 200, body
    assert body["kind"] == "pdf"
    assert body["pages"] == 1
    assert "ResearchForge PDF preview" in body["text"]
    assert body["note"] == ""


def test_pdf_preview_survives_a_broken_file(sidecar):
    project_id, root = _project(sidecar, "Broken pdf")
    (root / "broken.pdf").write_bytes(b"%PDF-1.7\nnot really a pdf\n")
    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/file?rel=broken.pdf")
    assert status == 200
    assert body["kind"] == "pdf"
    assert body["note"].startswith("could not read the PDF")


def test_pdf_bytes_returns_the_original_file(sidecar):
    """The reading workspace renders the real page, so it needs the exact bytes."""
    project_id, root = _project(sidecar, "Pdf bytes project")
    pdf = _minimal_pdf("ResearchForge page rendering")
    (root / "paper.pdf").write_bytes(pdf)

    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/pdf-bytes?rel=paper.pdf")
    assert status == 200, body
    assert body["mime"] == "application/pdf"
    assert body["bytes"] == len(pdf)
    assert base64.b64decode(body["dataBase64"]) == pdf


def test_pdf_bytes_refuses_paths_outside_the_project(sidecar):
    project_id, _root = _project(sidecar, "Pdf escape project")
    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/pdf-bytes?rel=../outside.pdf")
    assert status == 400 and "error" in body


def test_pdf_bytes_only_serves_pdf_files(sidecar):
    project_id, root = _project(sidecar, "Pdf suffix project")
    (root / "notes.md").write_text("not a pdf", encoding="utf-8")
    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/pdf-bytes?rel=notes.md")
    assert status == 400 and "only .pdf" in body["error"]


def test_pdf_bytes_refuses_a_file_over_the_reader_cap(sidecar):
    project_id, root = _project(sidecar, "Pdf huge project")
    huge = root / "huge.pdf"
    with huge.open("wb") as handle:
        handle.truncate(41 * 1024 * 1024)
    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/pdf-bytes?rel=huge.pdf")
    assert status == 413, body
    assert "at most" in body["error"]


def test_pdf_route_returns_paragraph_objects(sidecar):
    """`PdfPageView.paragraphs` is a list; a bare count broke the reading pane."""
    project_id, root = _project(sidecar, "Pdf paragraphs project")
    (root / "paper.pdf").write_bytes(_minimal_pdf("ResearchForge paragraph list"))

    status, body = sidecar.call("GET", f"/v1/projects/{project_id}/pdf?rel=paper.pdf")
    assert status == 200, body
    assert body["pages"] == 1
    assert isinstance(body["paragraphs"], list) and body["paragraphs"], body["paragraphs"]
    first = body["paragraphs"][0]
    assert set(first) == {"page", "offset", "text"}
    assert first["page"] == 1
    assert "ResearchForge" in first["text"]
    assert body["paragraphCount"] >= 1


def _minimal_pdf(text: str) -> bytes:
    """A one-page PDF with one line of text, built by hand (no extra deps)."""
    content = f"BT /F1 18 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode("ascii")
    return bytes(out)
