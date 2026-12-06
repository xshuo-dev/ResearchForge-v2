"""RC6.1 Evidence Graph: node creation, edges, duplicate/invalid handling (unit, real DB)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import (
    DuplicateEntityError,
    DuplicateRelationError,
    EvidenceGraphError,
    EvidenceGraphService,
    NotFoundError,
    VerificationError,
)


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def graph(store: Store) -> EvidenceGraphService:
    return EvidenceGraphService(store)


def _full_chain(graph, project_id="p1"):
    claim = graph.create_claim(project_id, "Graph 节点与边真实持久化测试")
    source = graph.create_source(project_id, "pdf", title="Sample Paper", authors=["A. Author"])
    evidence = graph.create_evidence(project_id, "an original quote from the paper")
    locator = graph.create_locator(project_id, source["source_id"], "page", page=12)
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator(project_id, evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence(project_id, claim["claim_id"], evidence["evidence_id"], "support")
    return claim, source, evidence, locator


# ------------------------------------------------------------------ claims
def test_create_and_get_claim(graph):
    created = graph.create_claim("p1", "这是一个论文论点", kind="statement")
    assert created["claim_id"]
    assert created["text"] == "这是一个论文论点"
    fetched = graph.get_claim("p1", created["claim_id"])
    assert fetched["claim_id"] == created["claim_id"]


def test_claim_requires_minimum_text(graph):
    with pytest.raises(EvidenceGraphError):
        graph.create_claim("p1", "short")


def test_duplicate_claim_id_refused(graph):
    graph.create_claim("p1", "第一个论点内容足够长", claim_id="dup")
    with pytest.raises(DuplicateEntityError):
        graph.create_claim("p1", "另一个不同的论点文本", claim_id="dup")
    assert len(graph.list_claims("p1")) == 1


def test_get_unknown_claim_raises(graph):
    with pytest.raises(NotFoundError):
        graph.get_claim("p1", "missing")


# ------------------------------------------------------------------ sources
def test_create_source_and_query(graph):
    source = graph.create_source(
        "p1", "pdf", title="Real Paper", authors=["A. Author", "B. Author"],
        doi="10.1000/xyz", year=2024,
    )
    fetched = graph.get_source("p1", source["source_id"])
    assert fetched["title"] == "Real Paper"
    assert fetched["authors"] == ["A. Author", "B. Author"]
    assert fetched["doi"] == "10.1000/xyz"


def test_source_doi_is_natural_key_and_not_duplicated(graph):
    a = graph.create_source("p1", "pdf", title="One", doi="10.1000/dup")
    b = graph.create_source("p1", "pdf", title="Two", doi="10.1000/DUP")
    assert a["source_id"] == b["source_id"]
    assert len(graph.list_sources("p1")) == 1


def test_invalid_source_kind_and_doi_state_refused(graph):
    with pytest.raises(EvidenceGraphError):
        graph.create_source("p1", "nope")
    with pytest.raises(EvidenceGraphError):
        graph.create_source("p1", "pdf", doi_verification="maybe")


# ------------------------------------------------------------------ evidence
def test_create_and_get_evidence(graph):
    evidence = graph.create_evidence("p1", "原文片段需要保留的文本")
    assert evidence["quote"] == "原文片段需要保留的文本"
    assert evidence["quote_sha256"]
    fetched = graph.get_evidence("p1", evidence["evidence_id"])
    assert fetched["quote"] == evidence["quote"]


def test_duplicate_evidence_refused(graph):
    graph.create_evidence("p1", "same quote text", evidence_id="evd_x")
    with pytest.raises(DuplicateEntityError):
        graph.create_evidence("p1", "different", evidence_id="evd_x")


def test_unknown_evidence_raises(graph):
    with pytest.raises(NotFoundError):
        graph.get_evidence("p1", "nope")


# ------------------------------------------------------------------ locators
def test_create_locator_and_query(graph):
    source = graph.create_source("p1", "pdf", title="T")
    locator = graph.create_locator("p1", source["source_id"], "page", page=7)
    fetched = graph.get_locator("p1", locator["locator_id"])
    assert fetched["page"] == 7
    assert fetched["source_id"] == source["source_id"]


def test_locator_requires_existing_source(graph):
    with pytest.raises(NotFoundError):
        graph.create_locator("p1", "ghost", "page", page=1)


def test_invalid_locator_kind_refused(graph):
    source = graph.create_source("p1", "pdf", title="T")
    with pytest.raises(EvidenceGraphError):
        graph.create_locator("p1", source["source_id"], "notakind")


# ------------------------------------------------------------------ edges
def test_claim_evidence_edge(graph):
    claim, _, evidence, _ = _full_chain(graph)
    graph_out = graph.get_claim_graph("p1", claim["claim_id"])
    assert any(e["evidence_id"] == evidence["evidence_id"] for e in graph_out["evidence"])


def test_duplicate_claim_evidence_refused(graph):
    claim, _, evidence, _ = _full_chain(graph)
    with pytest.raises(DuplicateRelationError):
        graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")


def test_invalid_support_type_refused(graph):
    claim, _, evidence, _ = _full_chain(graph)
    with pytest.raises(EvidenceGraphError):
        graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "yes")


def test_edge_with_unknown_node_refused(graph):
    claim = graph.create_claim("p1", "一个足够长的论点文本")
    evidence = graph.create_evidence("p1", "一段证据原文")
    with pytest.raises(NotFoundError):
        graph.link_claim_evidence("p1", "ghost", evidence["evidence_id"], "support")
    with pytest.raises(NotFoundError):
        graph.link_claim_evidence("p1", claim["claim_id"], "ghost", "support")
    with pytest.raises(NotFoundError):
        graph.link_evidence_source("p1", evidence["evidence_id"], "ghost")


def test_duplicate_evidence_source_and_locator_refused(graph):
    claim, source, evidence, locator = _full_chain(graph)
    with pytest.raises(DuplicateRelationError):
        graph.link_evidence_source("p1", evidence["evidence_id"], source["source_id"])
    with pytest.raises(DuplicateRelationError):
        graph.link_evidence_locator("p1", evidence["evidence_id"], locator["locator_id"])


def test_citation_creation_and_duplicate(graph):
    claim, source, _, _ = _full_chain(graph)
    citation = graph.create_citation("p1", claim["claim_id"], source["source_id"])
    assert citation["citationId"]
    with pytest.raises(DuplicateEntityError):
        graph.create_citation("p1", claim["claim_id"], source["source_id"], citation_id=citation["citationId"])
