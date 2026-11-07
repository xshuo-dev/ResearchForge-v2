"""P3 integration: the thesis workspace over the real sidecar HTTP API.

The literature test talks to Crossref once, for one query, with the provider's own rate limit.
It asserts what the API really returned (titles, provenance, status) instead of assuming success,
and when the network is unavailable it fails loudly rather than skipping quietly.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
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
        self.token = "t" * 40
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
    instance = Sidecar(scratch / "run")
    try:
        yield instance
    finally:
        instance.close()


def make_project(sidecar: Sidecar, name: str = "论文项目") -> str:
    status, payload = sidecar.call("POST", "/v1/projects", {"name": name})
    assert status == 200, payload
    return payload["project"]["project_id"]


def test_thesis_workspace_over_http(sidecar):
    project_id = make_project(sidecar)

    status, payload = sidecar.call(
        "POST",
        "/v1/thesis",
        {"projectId": project_id, "title": "基于对比学习的短文本分类", "degree": "undergraduate", "school": "示例大学"},
    )
    assert status == 200, payload
    assert len(payload["chapters"]) == 10
    assert payload["project"]["degreeLabel"] == "本科"

    status, payload = sidecar.call(
        "PUT",
        f"/v1/thesis/{project_id}/chapter",
        {"chapterId": "ch_intro", "body": "图 1: 研究框架\n\n如图 1 所示，方法有效。\n\n图 7 尚未绘制。"},
    )
    assert status == 200, payload
    assert payload["version"] == 1
    problems = {(item["kind"], item["target"]) for item in payload["numbering"]["problems"]}
    assert ("figure", "7") in problems

    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}")
    assert status == 200
    assert payload["project"]["title"] == "基于对比学习的短文本分类"
    assert payload["integrity"]["ok"] is True

    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/claims", {"text": "没有来源支撑的断言", "sources": []}
    )
    assert status == 200, payload
    assert payload["status"] == "unsupported"
    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}/claims")
    assert payload["summary"]["byStatus"]["unsupported"] == 1

    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/comments", {"chapterId": "ch_intro", "body": "补充对比实验"}
    )
    assert status == 200, payload
    comment_id = payload["comment"]["commentId"]
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/comments/{comment_id}/resolve", {"state": "addressed", "resolution": "3.2 节"}
    )
    assert status == 200 and payload["comment"]["state"] == "addressed"

    status, payload = sidecar.call(
        "POST",
        f"/v1/thesis/{project_id}/records",
        {"text": "@article{a, title={A Paper}, author={Ada}, year={2021}, journal={Nature}}", "format": "bibtex"},
    )
    assert status == 200 and payload["imported"] == 1
    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}/records?format=ris")
    assert status == 200 and "TY  - " in payload["text"]

    status, payload = sidecar.call("POST", f"/v1/thesis/{project_id}/export", {"stem": "thesis"})
    assert status == 200, payload
    assert payload["format"] == "docx" and payload["fallback"] is False
    exported = Path(payload["path"])
    assert exported.exists() and exported.stat().st_size > 10_000
    assert payload["sha256OnDisk"]


def test_thesis_export_fallback_is_reported(sidecar):
    project_id = make_project(sidecar, "降级导出")
    sidecar.call("POST", "/v1/thesis", {"projectId": project_id, "title": "降级导出测试"})
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/export", {"stem": "fallback", "forceFallback": True}
    )
    assert status == 200
    assert payload["fallback"] is True
    assert payload["format"] == "markdown"
    assert Path(payload["path"]).exists()


def test_thesis_unknown_project_is_refused(sidecar):
    status, payload = sidecar.call("GET", "/v1/thesis/prj_doesnotexist")
    assert status == 404, payload
    status, payload = sidecar.call("POST", "/v1/thesis", {"projectId": "prj_doesnotexist", "title": "x"})
    assert status == 404


def test_literature_search_and_verify_hit_the_real_api(sidecar):
    project_id = make_project(sidecar, "文献检索")
    sidecar.call("POST", "/v1/thesis", {"projectId": project_id, "title": "文献检索测试"})
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/search", {"provider": "crossref", "query": "attention is all you need", "limit": 3}
    )
    assert status == 200, payload
    works = payload["works"]
    assert works, "crossref returned no results; the network or the API changed"
    first = works[0]
    assert first["title"]
    assert first["provenance"]["provider"] == "crossref"
    assert first["provenance"]["status"] == 200
    assert first["provenance"]["url"].startswith("https://api.crossref.org/")

    status, payload = sidecar.call("GET", f"/v1/thesis/{project_id}")
    assert status == 200
    # a claim that cites nothing is still unsupported; literature alone proves nothing
    assert payload["integrity"]["ok"] is True


def test_literature_query_validation(sidecar):
    project_id = make_project(sidecar, "校验")
    sidecar.call("POST", "/v1/thesis", {"projectId": project_id, "title": "校验"})
    status, payload = sidecar.call("POST", f"/v1/thesis/{project_id}/search", {"query": ""})
    assert status == 400
    status, payload = sidecar.call(
        "POST", f"/v1/thesis/{project_id}/search", {"query": "x", "provider": "not-a-provider"}
    )
    assert status == 400
