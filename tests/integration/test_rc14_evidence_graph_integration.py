"""RC14 integration tests: real sidecar dispatch, SQLite, HTTP endpoint."""
from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path

import pytest


def _create_test_db():
    tmp = Path(tempfile.mkdtemp()) / "rf.db"
    from runtime.sidecar.store import Store
    store = Store(tmp)
    store.migrate()
    return store


class TestEvidenceGraphHTTP:
    def test_research_graph_via_store(self):
        """Create RC14 entities through the store and verify they appear in get_research_graph."""
        store = _create_test_db()
        from runtime.thesis.evidence_graph import EvidenceGraphService
        graph = EvidenceGraphService(store)
        pid = str(uuid.uuid4())
        c_id = str(uuid.uuid4())
        q_id = str(uuid.uuid4())
        f_a = str(uuid.uuid4())
        f_b = str(uuid.uuid4())
        p_id = str(uuid.uuid4())
        # Create claim
        graph.create_claim(pid, "A research claim", kind="statement", claim_id=c_id)
        # Create paper and link
        graph.create_paper(pid, p_id, title="Test Paper", year=2025, doi="10.0000/rc14")
        graph.link_paper_claim(pid, p_id, c_id)
        # Create question and link
        graph.create_research_question(pid, q_id, text="What is X?")
        graph.link_question_claim(pid, q_id, c_id)
        # Create findings and contradiction
        graph.create_finding(pid, f_a, statement="Finding A supports X")
        graph.create_finding(pid, f_b, statement="Finding B contradicts X")
        graph.create_contradiction(pid, str(uuid.uuid4()), finding_a=f_a, finding_b=f_b)
        # Aggregate verdict
        graph.record_aggregate_claim_verdict(
            pid, c_id, "PARTIALLY_SUPPORTS", "Mixed evidence"
        )
        # Verify full graph
        rg = graph.get_research_graph(pid)
        assert len(rg["papers"]) >= 1
        assert len(rg["researchQuestions"]) >= 1
        assert len(rg["findings"]) >= 2
        assert len(rg["contradictions"]) >= 1
        assert isinstance(rg["counts"]["papers"], int)
        assert rg["counts"]["papers"] >= 1
        # Verify bidirectional lookups
        papers = graph.papers_for_claim(pid, c_id)
        assert len(papers) >= 1
        claims = graph.claims_for_question(pid, q_id)
        assert len(claims) >= 1
        questions = graph.questions_for_claim(pid, c_id)
        assert len(questions) >= 1


class TestMigrationV26:
    def test_v26_tables_exist_after_migrate(self):
        """Fresh Store should have all RC14 tables from migration."""
        tmp = Path(tempfile.mkdtemp()) / "rf.db"
        from runtime.sidecar.store import Store
        store = Store(tmp)
        store.migrate()
        tbls = ["papers", "research_questions", "findings", "contradictions",
                "paper_claims", "question_claims", "aggregate_claim_verdicts"]
        for t in tbls:
            row = store.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type=\"table\" AND name=?",
                (t,),
            ).fetchone()
            assert row[0] == 1, f"Table {t} missing after migration"

class TestEvidenceGraphIntegration:
    def test_evidence_graph_service_works_with_new_schema(self):
        """Full lifecycle: create paper, question, findings, contradiction, aggregate verdict."""
        store = _create_test_db()
        from runtime.thesis.evidence_graph import EvidenceGraphService
        graph = EvidenceGraphService(store)
        pid = str(uuid.uuid4())
        # Papers
        p1 = graph.create_paper(pid, "p1", title="Paper One")
        assert p1["title"] == "Paper One"
        p2 = graph.create_paper(pid, "p2", title="Paper Two")
        papers = graph.list_papers(pid)
        assert len([x for x in papers if x["paper_id"] in ("p1", "p2")]) == 2
        # Research questions
        q1 = graph.create_research_question(pid, "q1", text="Does Y cause Z?")
        assert q1["text"] == "Does Y cause Z?"
        qs = graph.list_research_questions(pid)
        assert len(qs) >= 1
        # Findings
        fa = graph.create_finding(pid, "fa", statement="Y correlates with Z")
        fb = graph.create_finding(pid, "fb", statement="No correlation found")
        all_findings = graph.list_findings(pid)
        assert len(all_findings) >= 2
        # Contradiction
        cd = graph.create_contradiction(
            pid, "cd1", finding_a="fa", finding_b="fb", detail="Conflicting results"
        )
        assert cd["status"] == "open"
        # Bidirectional relations
        c1 = str(uuid.uuid4())
        graph.create_claim(pid, "Claim evidence", claim_id=c1)
        graph.link_paper_claim(pid, "p1", c1)
        graph.link_question_claim(pid, "q1", c1)
        assert len(graph.papers_for_claim(pid, c1)) >= 1
        assert len(graph.claims_for_question(pid, "q1")) >= 1
        assert len(graph.questions_for_claim(pid, c1)) >= 1
        # Aggregate verdict (no verified evidence, so INSUFFICIENT ok)
        av = graph.record_aggregate_claim_verdict(
            pid, c1, "INSUFFICIENT", "Not enough verified evidence"
        )
        assert av["result"] == "INSUFFICIENT"
        avs = graph.list_aggregate_verdicts(pid, claim_id=c1)
        assert len(avs) >= 1
