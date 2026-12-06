"""RC21.1: HTTP routes for the RC6.1 evidence graph, over a real SQLite store.

Drives ``Sidecar.handle`` directly, so route parsing, the service layer and the
database are all the production code paths.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store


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
    return Sidecar(scratch, store, "rc21-token", projects_root)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body)


PROJECT = "prj_rc21"


def _seed_graph(sidecar: Sidecar) -> tuple[str, str, str]:
    _, claim = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims",
        "POST",
        {"text": "Retrieval augmented decoding improves factuality.", "createdBy": "tester"},
    )
    _, source = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/sources",
        "POST",
        {
            "kind": "pdf",
            "title": "Real paper",
            "authors": ["A. Author"],
            "doi": "10.1038/nature12373",
            "year": 2013,
        },
    )
    _, evidence = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/evidence",
        "POST",
        {"quote": "RAG reduces hallucination on open-domain QA.", "createdBy": "tester"},
    )
    return claim["claim"]["claim_id"], source["source"]["source_id"], evidence["evidence"]["evidence_id"]


def test_create_and_list_claims(sidecar: Sidecar):
    claim_id, _, _ = _seed_graph(sidecar)
    status, listed = _call(sidecar, f"/thesis/{PROJECT}/graph/claims")
    assert status == 200
    assert [item["claim_id"] for item in listed["claims"]] == [claim_id]

    status, single = _call(sidecar, f"/thesis/{PROJECT}/graph/claims/{claim_id}")
    assert status == 200
    assert single["claim"]["claim_id"] == claim_id


def test_claim_text_validation(sidecar: Sidecar):
    status, payload = _call(
        sidecar, f"/thesis/{PROJECT}/graph/claims", "POST", {"text": "short"}
    )
    assert status == 400
    assert "8 characters" in payload["error"]


def test_source_doi_dedupe_returns_existing_row(sidecar: Sidecar):
    _, first = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/sources",
        "POST",
        {"kind": "pdf", "title": "One", "doi": "10.1000/XYZ"},
    )
    _, second = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/sources",
        "POST",
        {"kind": "pdf", "title": "Two", "doi": "10.1000/xyz"},
    )
    assert first["source"]["source_id"] == second["source"]["source_id"]
    assert second["source"]["doi"] == "10.1000/xyz"


def test_link_claim_evidence_and_duplicate_rejected(sidecar: Sidecar):
    claim_id, _, evidence_id = _seed_graph(sidecar)
    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims/{claim_id}/evidence",
        "POST",
        {"evidenceId": evidence_id, "support": "support"},
    )
    assert status == 200
    assert payload["link"]["support"] == "support"

    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims/{claim_id}/evidence",
        "POST",
        {"evidenceId": evidence_id, "support": "support"},
    )
    assert status == 400
    assert "already relates" in payload["error"]


def test_link_rejects_unknown_entity_and_bad_support(sidecar: Sidecar):
    claim_id, _, evidence_id = _seed_graph(sidecar)
    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims/{claim_id}/evidence",
        "POST",
        {"evidenceId": "evd_missing", "support": "support"},
    )
    assert status == 400
    assert "unknown evidence" in payload["error"]

    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims/{claim_id}/evidence",
        "POST",
        {"evidenceId": evidence_id, "support": "maybe"},
    )
    assert status == 400
    assert "support type" in payload["error"]


def test_evidence_source_link_and_reverse_lookup(sidecar: Sidecar):
    _, source_id, evidence_id = _seed_graph(sidecar)
    status, _ = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/evidence/{evidence_id}/sources",
        "POST",
        {"sourceId": source_id},
    )
    assert status == 200

    status, payload = _call(sidecar, f"/thesis/{PROJECT}/graph/sources/{source_id}/evidence")
    assert status == 200
    assert [item["evidence_id"] for item in payload["evidence"]] == [evidence_id]


def test_claim_graph_and_trace_report_missing_locator(sidecar: Sidecar):
    claim_id, source_id, evidence_id = _seed_graph(sidecar)
    _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/evidence/{evidence_id}/sources",
        "POST",
        {"sourceId": source_id},
    )
    _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/claims/{claim_id}/evidence",
        "POST",
        {"evidenceId": evidence_id, "support": "support"},
    )

    status, graph = _call(sidecar, f"/thesis/{PROJECT}/graph/claims/{claim_id}/graph")
    assert status == 200
    assert graph["status"] == "unverified"
    assert graph["evidence"][0]["sources"][0]["source_id"] == source_id
    assert graph["evidence"][0]["locators"] == []

    status, trace = _call(sidecar, f"/thesis/{PROJECT}/graph/claims/{claim_id}/trace")
    assert status == 200
    assert trace["hasEvidence"] is True
    assert trace["hasSource"] is True
    assert trace["hasLocator"] is False
    assert trace["fullyTraced"] is False


def test_verify_rejects_self_declared_verified(sidecar: Sidecar):
    _, _, evidence_id = _seed_graph(sidecar)
    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/evidence/{evidence_id}/verify",
        "POST",
        {"status": "verified", "method": "model", "verifier": "llm"},
    )
    assert status == 400
    assert "verified" in payload["error"].lower()

    status, payload = _call(
        sidecar,
        f"/thesis/{PROJECT}/graph/evidence/{evidence_id}/verify",
        "POST",
        {"status": "unverifiable", "method": "manual", "detail": {"reason": "no pdf"}},
    )
    assert status == 200
    assert payload["verification"]["status"] == "unverifiable"

    status, listed = _call(sidecar, f"/thesis/{PROJECT}/graph/verifications")
    assert status == 200
    assert len(listed["verifications"]) == 1


def test_unknown_claim_returns_error(sidecar: Sidecar):
    status, payload = _call(sidecar, f"/thesis/{PROJECT}/graph/claims/clm_missing")
    assert status == 400
    assert "unknown claim" in payload["error"]


def test_graph_survives_store_reopen(scratch: Path):
    db_dir = scratch / "db"
    store = Store(db_dir)
    sidecar = Sidecar(scratch, store, "t", scratch / "projects")
    claim_id, _, _ = _seed_graph(sidecar)
    store.close()

    reopened = Store(db_dir)
    try:
        sidecar2 = Sidecar(scratch, reopened, "t", scratch / "projects")
        status, payload = _call(sidecar2, f"/thesis/{PROJECT}/graph/claims")
        assert status == 200
        assert [item["claim_id"] for item in payload["claims"]] == [claim_id]
    finally:
        reopened.close()


