"""RC22 integration: Zotero/GROBID/semantic routes over the real sidecar dispatch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store
from runtime.thesis.project_manager import ResearchProjectService


CSL_SAMPLE = json.dumps([
    {
        "type": "article-journal",
        "title": "Attention Is All You Need",
        "DOI": "10.5555/3295222",
        "issued": {"date-parts": [[2017]]},
        "container-title": "NeurIPS",
        "author": [{"given": "Ashish", "family": "Vaswani"}],
    },
    {"title": "", "note": "skipped"},
])


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    store = Store(state / "rf.db")
    store.migrate()
    yield Sidecar(state, store, "rc22-route-token", projects)


@pytest.fixture()
def project(sidecar: Sidecar) -> str:
    svc = ResearchProjectService(sidecar.store)
    root = sidecar.root / "proj"
    root.mkdir(parents=True, exist_ok=True)
    return svc.create_project("rc22", str(root))["project_id"]


def _call(server: Sidecar, path: str, method: str, payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return server.handle(method, "/v1" + path, body)


def test_zotero_import_and_export_route(sidecar: Sidecar, project: str):
    status, payload = _call(sidecar, f"/projects/{project}/zotero/import", "POST", {"cslJson": CSL_SAMPLE})
    assert status == 200, payload
    assert payload["imported"] == 1
    assert payload["skipped"] and "no title" in payload["skipped"][0]

    status, payload = _call(sidecar, f"/projects/{project}/zotero/export", "GET")
    assert status == 200, payload
    exported = json.loads(payload["text"])
    assert exported[0]["title"] == "Attention Is All You Need"
    assert exported[0]["DOI"] == "10.5555/3295222"


def test_grobid_status_route_is_honest(sidecar: Sidecar, project: str, monkeypatch):
    monkeypatch.delenv("RF_GROBID_URL", raising=False)
    status, payload = _call(sidecar, f"/projects/{project}/grobid/status", "GET")
    assert status == 200, payload
    assert payload["available"] is False
    assert payload["configured"] is False

    monkeypatch.setenv("RF_GROBID_URL", "http://127.0.0.1:8070")
    status, payload = _call(sidecar, f"/projects/{project}/grobid/status", "GET")
    assert status == 200, payload
    assert payload["available"] is True
    assert payload["configured"] is True


def test_semantic_index_and_search_route(sidecar: Sidecar, project: str):
    chunks = [
        {"chunkKey": "c1", "text": "Attention is all you need: transformer architecture"},
        {"chunkKey": "c2", "text": "Random walk sampling on graphs"},
    ]
    status, payload = _call(sidecar, f"/projects/{project}/retrieval/index", "POST", {"kind": "evidence", "chunks": chunks})
    assert status == 200, payload
    assert payload["indexed"] == 2

    texts = {item["chunkKey"]: item["text"] for item in chunks}
    status, payload = _call(sidecar, f"/projects/{project}/retrieval/search", "POST", {
        "kind": "evidence", "query": "transformer attention", "texts": texts, "limit": 1,
    })
    assert status == 200, payload
    assert payload["results"]
    assert payload["results"][0]["chunkKey"] == "c1"

    sidecar.store.close()
