"""RC13 integration tests: literature search, collection, notes, upload, reading.

Driven through the real Sidecar dispatch against a real store - nothing is mocked. Literature
providers are replaced with a deterministic in-process adapter so the retrieval + persistence
path is exercised exactly; real-network provider behaviour is covered separately.
"""

from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store
from runtime.thesis.literature import Work, dedup
from runtime.thesis.literature_search import LiteratureSearchEngine, SearchResult, enrich


class _ScriptedEngine(LiteratureSearchEngine):
    """A search engine whose provider returns a fixed, real Work."""

    def __init__(self, works, store=None, project_id=""):
        self._works = list(works)
        self.store = store
        self.project_id = project_id

    def search(self, query, *, providers=None, limit=10, strategy="keyword", keywords=None, project_id=""):
        collected = [w for w in self._works if query.lower() in (w.title or "").lower()]
        deduped = dedup(collected)
        unique = [enrich(w) for w in deduped["unique"]]
        result = SearchResult(
            query=query,
            strategy=strategy,
            works=unique,
            per_provider={"scripted": len(collected)},
            merged=deduped["merged"],
            elapsed_ms=1,
            status="ok",
        )
        self._record_history(result, limit=limit, project_id=project_id or self.project_id)
        return result

    def fetch_by_doi(self, doi, *, providers=None):
        return [enrich(w) for w in self._works if (w.doi or "").lower() == doi.lower()]


def _make_pdf(path: Path, pages: list[list[tuple[str, float, int]]]) -> Path:
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    for page in pages:
        for text, y, size in page:
            cv.setFont("Helvetica", size)
            cv.drawString(72, y, text)
        cv.showPage()
    cv.save()
    path.write_bytes(buf.getvalue())
    return path


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def sidecar(store: Store, scratch: Path) -> Sidecar:
    projects_root = scratch / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    sidecar = Sidecar(scratch, store, "rc13-token", projects_root)
    works = [
        Work(title="Transformer Attention Networks", doi="10.1/transformer", authors=["Vaswani", "Shazeer"],
             year=2017, venue="NeurIPS", abstract="We propose a transformer.", source="crossref",
             citation_count=1000, source_trust="peer_reviewed", literature_type="journal"),
        Work(title="Graph Neural Networks", doi="10.1/gnn", authors=["Kipf"], year=2016, venue="ICLR",
             abstract="We introduce GCNs.", source="crossref", citation_count=500),
    ]
    sidecar.projects_service.search = _ScriptedEngine(works, store=store)
    try:
        yield sidecar
    finally:
        for run in sidecar.dag.list_runs():
            if run.get("state") in ("running", "created", "cancelling", "paused"):
                try:
                    sidecar.dag.cancel(run["dag_id"])
                except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                    pass
        deadline = time.time() + 10.0
        while time.time() < deadline:
            pending = [r["dag_id"] for r in sidecar.dag.list_runs()
                       if r.get("state") in ("running", "created", "cancelling", "paused")]
            if not pending:
                break
            time.sleep(0.05)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body)


def _make_project(sidecar: Sidecar) -> str:
    status, resp = _call(sidecar, "/projects", "POST", {"name": "Proj", "root": str(Path("proj-1").resolve())})
    assert status == 200
    return resp["project"]["project_id"]


def test_literature_search_returns_works(sidecar: Sidecar):
    pid = _make_project(sidecar)
    status, resp = _call(sidecar, f"/projects/{pid}/literature/search", "POST", {"query": "transformer"})
    assert status == 200
    search = resp["search"]
    assert search["count"] == 1
    assert search["works"][0]["title"] == "Transformer Attention Networks"
    assert search["works"][0]["citationCount"] == 1000


def test_literature_search_collect_persists_metadata(sidecar: Sidecar, store: Store):
    pid = _make_project(sidecar)
    status, resp = _call(sidecar, f"/projects/{pid}/literature/search", "POST",
                         {"query": "transformer", "collect": True})
    assert status == 200
    assert len(resp["search"]["collected"]) == 1
    items = store.list_collection(pid)
    assert len(items) == 1
    assert items[0]["doi"] == "10.1/transformer"
    assert items[0]["citation_count"] == 1000
    assert items[0]["source_trust"] == "peer_reviewed"
    assert items[0]["quality_score"] > 0


def test_literature_search_history_recorded(sidecar: Sidecar):
    pid = _make_project(sidecar)
    _call(sidecar, f"/projects/{pid}/literature/search", "POST", {"query": "gnn"})
    status, resp = _call(sidecar, f"/projects/{pid}/literature/search-history")
    assert status == 200
    assert len(resp["history"]) == 1
    assert resp["history"][0]["query"] == "gnn"


def test_fetch_literature_by_doi(sidecar: Sidecar):
    pid = _make_project(sidecar)
    status, resp = _call(sidecar, f"/projects/{pid}/literature/doi", "POST",
                         {"doi": "10.1/gnn", "collect": True})
    assert status == 200
    assert resp["fetch"]["count"] == 1
    assert resp["fetch"]["works"][0]["title"] == "Graph Neural Networks"


def test_literature_notes_crud(sidecar: Sidecar, store: Store):
    pid = _make_project(sidecar)
    _call(sidecar, f"/projects/{pid}/literature/doi", "POST", {"doi": "10.1/gnn", "collect": True})
    item_id = store.list_collection(pid)[0]["item_id"]

    status, resp = _call(sidecar, f"/projects/{pid}/collect/{item_id}/notes", "POST",
                         {"body": "key insight", "kind": "note"})
    assert status == 200
    note_id = resp["note"]["note_id"]

    status, resp = _call(sidecar, f"/projects/{pid}/collect/{item_id}/notes")
    assert status == 200
    assert len(resp["notes"]) == 1

    status, resp = _call(sidecar, f"/projects/{pid}/collect/{item_id}/notes/{note_id}", "PUT",
                         {"body": "updated"})
    assert status == 200
    assert resp["note"]["body"] == "updated"

    status, resp = _call(sidecar, f"/projects/{pid}/collect/{item_id}/notes/{note_id}", "DELETE")
    assert status == 200
    status, resp = _call(sidecar, f"/projects/{pid}/collect/{item_id}/notes")
    assert len(resp["notes"]) == 0


def test_literature_upload_pdf_parses_and_collects(sidecar: Sidecar, store: Store, scratch: Path):
    pid = _make_project(sidecar)
    pdf = _make_pdf(scratch / "paper.pdf", [
        [("Transformer Attention Networks", 720, 14), ("A. Vaswani, B. Shazeer", 700, 10),
         ("1 Introduction", 660, 12), ("We propose a transformer architecture.", 640, 10),
         ("2 Methods", 620, 12), ("We evaluate the model on a benchmark.", 600, 10),
         ("1", 200, 10)],
    ])
    payload = {
        "kind": "pdf",
        "filename": "paper.pdf",
        "data": base64.b64encode(pdf.read_bytes()).decode("ascii"),
    }
    status, resp = _call(sidecar, f"/projects/{pid}/literature/upload", "POST", payload)
    assert status == 200
    document = resp["document"]
    assert document["kind"] == "pdf"
    assert document["pageCount"] == 1
    assert document["textAvailable"] is True
    assert document["title"]
    assert document["sha256"]
    assert document["sectionCount"] >= 2
    items = store.list_collection(pid)
    assert any(i["title"] == document["title"] for i in items)


def test_literature_upload_rejects_bad_kind(sidecar: Sidecar):
    pid = _make_project(sidecar)
    status, resp = _call(sidecar, f"/projects/{pid}/literature/upload", "POST", {"kind": "exe", "data": ""})
    assert status == 400


def test_literature_read_returns_grounded_fields(sidecar: Sidecar):
    pid = _make_project(sidecar)
    _call(sidecar, f"/projects/{pid}/literature/search", "POST", {"query": "transformer", "collect": True})
    item_id = sidecar.store.list_collection(pid)[0]["item_id"]
    status, resp = _call(sidecar, f"/projects/{pid}/literature/{item_id}/read", "POST",
                         {"text": "We propose a transformer. We evaluate on a benchmark. Limitation: small sample."})
    assert status == 200
    reading = resp["reading"]
    by_field = {f["field"]: f for f in reading["fields"]}
    assert reading["source"] == "rule"
    assert "We propose" in by_field["method"]["value"]
    assert by_field["limitations"]["confidence"] > 0


def test_literature_read_requires_text(sidecar: Sidecar):
    pid = _make_project(sidecar)
    _call(sidecar, f"/projects/{pid}/collect", "POST", {"title": "No abstract paper", "doi": "10.1/noabs"})
    item_id = sidecar.store.list_collection(pid)[0]["item_id"]
    status, resp = _call(sidecar, f"/projects/{pid}/literature/{item_id}/read", "POST", {"text": ""})
    assert status == 400
