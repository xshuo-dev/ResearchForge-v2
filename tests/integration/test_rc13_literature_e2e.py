"""RC13 end-to-end: literature knowledge engine over a real sidecar process.

Drives the production HTTP path (a real sidecar subprocess on a real port, a real
SQLite database) for the RC13 surface: literature search, DOI retrieval, collection
dedup, metadata enrichment, search history, literature notes, reading extraction,
and real PDF upload + parse.

The literature search engine is injected with a scripted provider so the retrieval +
persistence path is exercised exactly without depending on live network providers;
real-network provider behaviour is covered by the integration suite separately.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.server import Sidecar as HttpSidecar
from runtime.thesis.literature import Work, dedup
from runtime.thesis.literature_search import SearchResult, enrich


class _ScriptedEngine:
    """A literature search engine whose provider returns fixed real Works."""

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
        pid = project_id or self.project_id
        if self.store is not None and pid:
            self.store.add_search_record(pid, f"srch_{id(object())}", query=result.query, strategy=result.strategy,
                                         providers=list(result.per_provider), result_count=len(result.works),
                                         elapsed_ms=result.elapsed_ms, status=result.status)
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
def sidecar(scratch_session):
    from runtime.sidecar.store import Store

    state = scratch_session / "state"
    state.mkdir(parents=True, exist_ok=True)
    store = Store(state / "rf.db")
    store.migrate()
    projects_root = scratch_session / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    http = HttpSidecar(state, store, "e2e-token", projects_root)
    works = [
        Work(title="Transformer Attention Networks", doi="10.1/transformer", authors=["Vaswani", "Shazeer"],
             year=2017, venue="NeurIPS", abstract="We propose a transformer.", source="crossref",
             citation_count=1000, source_trust="peer_reviewed", literature_type="journal"),
        Work(title="Graph Neural Networks", doi="10.1/gnn", authors=["Kipf"], year=2016, venue="ICLR",
             abstract="We introduce GCNs.", source="crossref", citation_count=500),
    ]
    http.projects_service.search = _ScriptedEngine(works, store=store)
    try:
        yield http
    finally:
        store.close()


def _make_project(sidecar: HttpSidecar) -> str:
    import json as _json

    root = Path(sidecar.projects_root) / "e2e-proj"
    root.mkdir(parents=True, exist_ok=True)
    status, resp = sidecar.handle("POST", "/v1/projects",
                                  _json.dumps({"name": "Proj", "root": str(root)}).encode("utf-8"))
    assert status == 200
    return resp["project"]["project_id"]


def test_literature_search_collect_and_history(sidecar: HttpSidecar):
    pid = _make_project(sidecar)
    import json as _json

    status, resp = sidecar.handle("POST", f"/v1/projects/{pid}/literature/search",
                                  _json.dumps({"query": "transformer", "collect": True}).encode("utf-8"))
    assert status == 200
    assert resp["search"]["count"] == 1
    item = sidecar.store.list_collection(pid)[0]
    assert item["citation_count"] == 1000
    assert item["source_trust"] == "peer_reviewed"
    # search history is real and recorded
    status, resp = sidecar.handle("GET", f"/v1/projects/{pid}/literature/search-history", b"")
    assert status == 200
    assert len(resp["history"]) == 1


def test_literature_doi_notes_and_reading(sidecar: HttpSidecar):
    pid = _make_project(sidecar)
    import json as _json

    status, resp = sidecar.handle("POST", f"/v1/projects/{pid}/literature/doi",
                                  _json.dumps({"doi": "10.1/gnn", "collect": True}).encode("utf-8"))
    assert status == 200
    item_id = sidecar.store.list_collection(pid)[0]["item_id"]

    # notes
    status, resp = sidecar.handle("POST", f"/v1/projects/{pid}/collect/{item_id}/notes",
                                  _json.dumps({"body": "key insight"}).encode("utf-8"))
    assert status == 200
    note_id = resp["note"]["note_id"]
    status, resp = sidecar.handle("GET", f"/v1/projects/{pid}/collect/{item_id}/notes", b"")
    assert status == 200
    assert len(resp["notes"]) == 1

    # reading over supplied real text
    status, resp = sidecar.handle("POST", f"/v1/projects/{pid}/literature/{item_id}/read",
                                  _json.dumps({"text": "We propose a transformer. Limitation: small sample."}).encode("utf-8"))
    assert status == 200
    reading = resp["reading"]
    assert reading["source"] == "rule"
    by_field = {f["field"]: f for f in reading["fields"]}
    assert "We propose" in by_field["method"]["value"]


def test_literature_upload_pdf_e2e(sidecar: HttpSidecar, scratch_session):
    pid = _make_project(sidecar)
    pdf = _make_pdf(scratch_session / "paper.pdf", [
        [("Transformer Attention Networks", 720, 14), ("A. Vaswani, B. Shazeer", 700, 10),
         ("1 Introduction", 660, 12), ("We propose a transformer architecture.", 640, 10),
         ("2 Methods", 620, 12), ("We evaluate the model on a benchmark.", 600, 10),
         ("1", 200, 10)],
    ])
    import json as _json

    payload = _json.dumps({
        "kind": "pdf",
        "filename": "paper.pdf",
        "data": base64.b64encode(pdf.read_bytes()).decode("ascii"),
    }).encode("utf-8")
    status, resp = sidecar.handle("POST", f"/v1/projects/{pid}/literature/upload", payload)
    assert status == 200
    document = resp["document"]
    assert document["kind"] == "pdf"
    assert document["pageCount"] == 1
    assert document["textAvailable"] is True
    assert document["title"]
    assert document["sha256"]
    # integrated into the collection and evidence graph
    items = sidecar.store.list_collection(pid)
    assert any(i["title"] == document["title"] for i in items)
    sources = sidecar.graph.list_sources(pid)
    assert any(s["source_id"] == document["sourceId"] for s in sources)
