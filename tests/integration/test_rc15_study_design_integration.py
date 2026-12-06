"""RC15 integration tests against real Store + SQLite."""
from __future__ import annotations
import tempfile, uuid
from pathlib import Path
import pytest


def _store():
    from runtime.sidecar.store import Store
    s = Store(Path(tempfile.mkdtemp()) / "rf.db")
    s.migrate()
    return s


class TestStudyDesignIntegration:
    def test_full_lifecycle(self):
        from runtime.thesis.study_design import IntelligentDesignService
        s = _store()
        svc = IntelligentDesignService(s)
        pid = "proj_" + uuid.uuid4().hex[:8]
        # Create design + hypotheses + experiments + gaps
        d = svc.create_study_design(pid, "Longitudinal study", kind="observational",
            question_ids=["rq1", "rq2"], variables={"iv": ["age"], "dv": ["score"]},
            sample_size="n=500", inclusion_criteria=["adults"],
            exclusion_criteria=["pregnant"])
        h1 = svc.create_hypothesis(pid, "Age predicts score", direction="positive", design_id=d.design_id)
        h2 = svc.create_hypothesis(pid, "No effect of age", direction="none", design_id=d.design_id)
        e1 = svc.create_experiment_design(pid, hypothesis_id=h1.hypothesis_id,
            design_type="observational", outcome_measures=["score"],
            randomization="none", blinding="none")
        g1 = svc.create_research_gap(pid, domain="aging", description="Lack of longitudinal data",
            evidence_covered=["p1"], evidence_missing=["p2"], severity="high")
        # Verify readback
        designs = svc.list_study_designs(pid)
        assert len(designs) == 1
        assert designs[0].question_ids == ["rq1", "rq2"]
        hyphs = svc.list_hypotheses(pid, design_id=d.design_id)
        assert len(hyphs) == 2
        exps = svc.list_experiment_designs(pid, hypothesis_id=h1.hypothesis_id)
        assert len(exps) == 1
        gaps = svc.list_research_gaps(pid, severity="high")
        assert len(gaps) == 1
        # Full view
        view = svc.get_research_design(pid)
        assert view["counts"] == {"studyDesigns": 1, "hypotheses": 2,
                                  "experimentDesigns": 1, "researchGaps": 1}
        assert len(view["studyDesigns"][0]["hypotheses"]) == 2

    def test_hypothesis_claim_linking(self):
        from runtime.thesis.study_design import IntelligentDesignService
        s = _store()
        svc = IntelligentDesignService(s)
        pid = "proj_" + uuid.uuid4().hex[:8]
        h = svc.create_hypothesis(pid, "Treatment works")
        svc.link_claim_to_hypothesis(pid, h.hypothesis_id, "clm_a")
        svc.link_claim_to_hypothesis(pid, h.hypothesis_id, "clm_b")
        svc.link_claim_to_hypothesis(pid, h.hypothesis_id, "clm_a")  # duplicate ignored
        got = svc.get_hypothesis(pid, h.hypothesis_id)
        assert got.supporting_evidence == ["clm_a", "clm_b"]

    def test_project_isolation(self):
        from runtime.thesis.study_design import IntelligentDesignService
        s = _store()
        svc = IntelligentDesignService(s)
        p1 = "proj_" + uuid.uuid4().hex[:8]
        p2 = "proj_" + uuid.uuid4().hex[:8]
        svc.create_study_design(p1, "Project 1 design")
        svc.create_study_design(p2, "Project 2 design")
        assert len(svc.list_study_designs(p1)) == 1
        assert len(svc.list_study_designs(p2)) == 1
        assert svc.list_study_designs(p1)[0].title == "Project 1 design"

    def test_migration_v27(self):
        s = _store()
        assert s.schema_version >= 27
        for t in ["study_designs", "hypotheses", "experiment_designs", "research_gaps"]:
            row = s.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            assert row[0] == 1

    def test_migration_idempotent(self):
        s = _store()
        before = s.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        s.migrate()
        after = s.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        assert before == after
