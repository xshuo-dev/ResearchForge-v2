"""RC14 Evidence Graph extension unit tests."""
from __future__ import annotations

import sqlite3
import tempfile
import uuid
from pathlib import Path

import pytest

def _make_store():
    tmp = Path(tempfile.mkdtemp()) / "rf.db"
    from runtime.sidecar.store import Store
    store = Store(tmp)
    store.migrate()
    return store

@pytest.fixture()
def store():
    s = _make_store()
    yield s

@pytest.fixture()
def graph(store):
    from runtime.thesis.evidence_graph import EvidenceGraphService
    return EvidenceGraphService(store)

@pytest.fixture()
def project_id(graph):
    pid = str(uuid.uuid4())
    graph.create_claim(pid, "placeholder claim", kind="question")
    return pid


class TestPaper:
    def test_create_and_get_paper(self, graph, project_id):
        pid = str(uuid.uuid4())
        paper = graph.create_paper(
            project_id, pid, title="Test paper",
            authors=["Alice"], year=2025, doi="10.0000/test"
        )
        assert paper["paper_id"] == pid
        assert paper["title"] == "Test paper"
        assert paper["authors"] == ["Alice"]
        got = graph.get_paper(project_id, pid)
        assert got["paper_id"] == pid

    def test_list_papers_empty(self, graph, project_id):
        assert graph.list_papers(project_id) == []

    def test_link_paper_claim(self, graph, project_id):
        p_id = str(uuid.uuid4())
        c_id = str(uuid.uuid4())
        graph.create_paper(project_id, p_id, title="P")
        graph.create_claim(project_id, "C text here", claim_id=c_id)
        result = graph.link_paper_claim(project_id, p_id, c_id)
        assert result["linked"] is True

    def test_link_duplicate_claim_ignored(self, graph, project_id):
        p_id = c_id = str(uuid.uuid4())
        graph.create_paper(project_id, p_id, title="P")
        graph.create_claim(project_id, "C text here", claim_id=c_id)
        graph.link_paper_claim(project_id, p_id, c_id)
        first_call = graph.link_paper_claim(project_id, p_id, c_id)
        assert first_call["linked"] is True

    def test_papers_for_claim(self, graph, project_id):
        p_id = c_id = str(uuid.uuid4())
        graph.create_paper(project_id, p_id, title="P")
        graph.create_claim(project_id, "Claim text here", claim_id=c_id)
        graph.link_paper_claim(project_id, p_id, c_id)
        papers = graph.papers_for_claim(project_id, c_id)
        assert len(papers) == 1
        assert papers[0]["title"] == "P"


class TestResearchQuestion:
    def test_create_and_get_question(self, graph, project_id):
        qid = str(uuid.uuid4())
        q = graph.create_research_question(
            project_id, qid, text="What causes X?"
        )
        assert q["text"] == "What causes X?"
        got = graph.get_research_question(project_id, qid)
        assert got["question_id"] == qid

    def test_list_questions_empty(self, graph, project_id):
        assert graph.list_research_questions(project_id) == []

    def test_link_question_claim(self, graph, project_id):
        qid = c_id = str(uuid.uuid4())
        graph.create_research_question(project_id, qid, text="Q?")
        graph.create_claim(project_id, "Answer text here", claim_id=c_id)
        result = graph.link_question_claim(project_id, qid, c_id)
        assert result["linked"] is True

    def test_claims_for_question(self, graph, project_id):
        qid = c_id = str(uuid.uuid4())
        graph.create_research_question(project_id, qid, text="Q?")
        graph.create_claim(project_id, "A claim here", claim_id=c_id)
        graph.link_question_claim(project_id, qid, c_id)
        claims = graph.claims_for_question(project_id, qid)
        assert len(claims) == 1

    def test_questions_for_claim(self, graph, project_id):
        qid = c_id = str(uuid.uuid4())
        graph.create_research_question(project_id, qid, text="Q?")
        graph.create_claim(project_id, "Claim text", claim_id=c_id)
        graph.link_question_claim(project_id, qid, c_id)
        qs = graph.questions_for_claim(project_id, c_id)
        assert len(qs) == 1
        assert qs[0]["text"] == "Q?"


class TestFinding:
    def test_create_finding(self, graph, project_id):
        fid = str(uuid.uuid4())
        f = graph.create_finding(project_id, fid, statement="Finding alpha")
        assert f["statement"] == "Finding alpha"
        assert f["confidence"] == 0.0

    def test_get_finding(self, graph, project_id):
        fid = str(uuid.uuid4())
        graph.create_finding(project_id, fid, statement="F1")
        got = graph.get_finding(project_id, fid)
        assert got["finding_id"] == fid

    def test_findings_with_claim_link(self, graph, project_id):
        c_id = str(uuid.uuid4())
        f_id = str(uuid.uuid4())
        graph.create_claim(project_id, "Claim text", claim_id=c_id)
        f = graph.create_finding(
            project_id, f_id, claim_id=c_id, statement="Linked finding"
        )
        assert f["claim_id"] == c_id
        findings = graph.list_findings(project_id, claim_id=c_id)
        assert len(findings) == 1

    def test_list_findings_all(self, graph, project_id):
        f1 = graph.create_finding(project_id, str(uuid.uuid4()), statement="F1")
        f2 = graph.create_finding(project_id, str(uuid.uuid4()), statement="F2")
        all_f = graph.list_findings(project_id)
        assert len(all_f) >= 2


class TestContradiction:
    def test_create_contradiction(self, graph, project_id):
        fa = str(uuid.uuid4())
        fb = str(uuid.uuid4())
        graph.create_finding(project_id, fa, statement="F A")
        graph.create_finding(project_id, fb, statement="F B")
        cd = str(uuid.uuid4())
        c = graph.create_contradiction(
            project_id, cd, finding_a=fa, finding_b=fb, detail="Conflict"
        )
        assert c["status"] == "open"
        assert c["detail"] == "Conflict"

    def test_self_contradiction_rejected(self, graph, project_id):
        fid = str(uuid.uuid4())
        graph.create_finding(project_id, fid, statement="Same")
        with pytest.raises(Exception):
            graph.create_contradiction(
                project_id, str(uuid.uuid4()),
                finding_a=fid, finding_b=fid
            )

    def test_list_contradictions(self, graph, project_id):
        fa = str(uuid.uuid4())
        fb = str(uuid.uuid4())
        graph.create_finding(project_id, fa, statement="A")
        graph.create_finding(project_id, fb, statement="B")
        graph.create_contradiction(project_id, str(uuid.uuid4()), finding_a=fa, finding_b=fb)
        cds = graph.list_contradictions(project_id)
        assert len(cds) >= 1

    def test_resolve_contradiction_filter(self, graph, project_id):
        fa = str(uuid.uuid4())
        fb = str(uuid.uuid4())
        graph.create_finding(project_id, fa, statement="X")
        graph.create_finding(project_id, fb, statement="Y")
        cd = graph.create_contradiction(
            project_id, str(uuid.uuid4()), finding_a=fa, finding_b=fb
        )
        cid = cd["contradiction_id"]
        graph.store.conn.execute(
            "UPDATE contradictions SET status='resolved' WHERE contradiction_id=? AND project_id=?",
            (cid, project_id),
        )
        graph.store.conn.commit()
        open_cd = graph.list_contradictions(project_id, status="open")
        assert len([c for c in open_cd if c["contradiction_id"] == cid]) == 0


class TestAggregateVerdict:
    def test_record_aggregate_verdict_suspicious_not_verified(self, graph, project_id):
        c_id = e_id = str(uuid.uuid4())
        graph.create_claim(project_id, "Claim text", claim_id=c_id)
        graph.create_evidence(project_id, evidence_id=e_id, quote="Some text")
        with pytest.raises(Exception):
            graph.record_aggregate_claim_verdict(
                project_id, c_id, "SUPPORTS", "Bad reason",
                evidence_ids=[e_id]
            )

    def test_record_aggregate_verdict_ok_insufficient(self, graph, project_id):
        c_id = str(uuid.uuid4())
        graph.create_claim(project_id, "Claim text", claim_id=c_id)
        v = graph.record_aggregate_claim_verdict(
            project_id, c_id, "INSUFFICIENT", "No evidence"
        )
        assert v["result"] == "INSUFFICIENT"
        assert v["evidence_ids"] == []

    def test_list_aggregate_verdicts(self, graph, project_id):
        c_id = str(uuid.uuid4())
        graph.create_claim(project_id, "X text here", claim_id=c_id)
        graph.record_aggregate_claim_verdict(
            project_id, c_id, "PARTIALLY_SUPPORTS", "Partial"
        )
        vlist = graph.list_aggregate_verdicts(project_id, claim_id=c_id)
        assert len(vlist) >= 1


class TestResearchGraph:
    def test_full_research_graph(self, graph, project_id):
        rg = graph.get_research_graph(project_id)
        assert "papers" in rg
        assert "researchQuestions" in rg
        assert "findings" in rg
        assert "contradictions" in rg
        assert "counts" in rg
        assert isinstance(rg["counts"]["papers"], int)


class TestMigration:
    def test_v26_migration(self, store):
        tbls = [
            "papers", "research_questions", "findings", "contradictions",
            "paper_claims", "question_claims", "aggregate_claim_verdicts"
        ]
        for t in tbls:
            row = store.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?",
                (t,),
            ).fetchone()
            assert row[0] == 1

    def test_v26_idempotent(self, store):
        initial = store.conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL"
        ).fetchall()
        store.migrate()
        after = store.conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL"
        ).fetchall()
        assert initial == after
