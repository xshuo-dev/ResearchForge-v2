"""RC15 Intelligent Study Design unit tests (real SQLite, no mocks)."""
from __future__ import annotations
import tempfile, uuid
from pathlib import Path
import pytest


def _store():
    from runtime.sidecar.store import Store
    s = Store(Path(tempfile.mkdtemp()) / "rf.db")
    s.migrate()
    return s


@pytest.fixture()
def store():
    return _store()


@pytest.fixture()
def svc(store):
    from runtime.thesis.study_design import IntelligentDesignService
    return IntelligentDesignService(store)


@pytest.fixture()
def pid():
    return "proj_" + uuid.uuid4().hex[:8]


class TestStudyDesign:
    def test_create_and_get(self, svc, pid):
        d = svc.create_study_design(pid, "Design A", kind="experimental",
            question_ids=["q1"], variables={"iv": ["x"]}, sample_size="n=50")
        assert d.design_id
        assert d.title == "Design A"
        got = svc.get_study_design(pid, d.design_id)
        assert got.variables == {"iv": ["x"]}
        assert got.question_ids == ["q1"]

    def test_empty_title_rejected(self, svc, pid):
        with pytest.raises(Exception):
            svc.create_study_design(pid, "   ")

    def test_list(self, svc, pid):
        svc.create_study_design(pid, "D1")
        svc.create_study_design(pid, "D2")
        assert len(svc.list_study_designs(pid)) == 2


class TestHypothesis:
    def test_create_and_get(self, svc, pid):
        d = svc.create_study_design(pid, "D")
        h = svc.create_hypothesis(pid, "H increases Y", direction="positive", design_id=d.design_id)
        assert h.status == "proposed"
        assert h.design_id == d.design_id
        got = svc.get_hypothesis(pid, h.hypothesis_id)
        assert got.statement == "H increases Y"

    def test_empty_statement_rejected(self, svc, pid):
        with pytest.raises(Exception):
            svc.create_hypothesis(pid, "")

    def test_invalid_status_rejected(self, svc, pid):
        h = svc.create_hypothesis(pid, "H")
        with pytest.raises(Exception):
            svc.update_hypothesis_status(pid, h.hypothesis_id, "bogus")

    def test_supported_status(self, svc, pid):
        h = svc.create_hypothesis(pid, "H")
        h2 = svc.update_hypothesis_status(pid, h.hypothesis_id, "supported")
        assert h2.status == "supported"

    def test_link_claim(self, svc, pid):
        h = svc.create_hypothesis(pid, "H")
        svc.link_claim_to_hypothesis(pid, h.hypothesis_id, "clm_1")
        svc.link_claim_to_hypothesis(pid, h.hypothesis_id, "clm_2")
        h2 = svc.get_hypothesis(pid, h.hypothesis_id)
        assert h2.supporting_evidence == ["clm_1", "clm_2"]

    def test_list_by_design(self, svc, pid):
        d = svc.create_study_design(pid, "D")
        svc.create_hypothesis(pid, "H1", design_id=d.design_id)
        svc.create_hypothesis(pid, "H2", design_id=d.design_id)
        svc.create_hypothesis(pid, "H3")
        assert len(svc.list_hypotheses(pid, design_id=d.design_id)) == 2


class TestExperimentDesign:
    def test_create_and_get(self, svc, pid):
        h = svc.create_hypothesis(pid, "H")
        e = svc.create_experiment_design(pid, hypothesis_id=h.hypothesis_id,
            design_type="rct", treatment_groups=["a"], control_group="placebo",
            outcome_measures=["y"], randomization="block", blinding="double", power="0.8")
        assert e.design_type == "rct"
        assert e.treatment_groups == ["a"]
        assert e.outcome_measures == ["y"]
        got = svc.get_experiment_design(pid, e.experiment_id)
        assert got.control_group == "placebo"

    def test_list_by_hypothesis(self, svc, pid):
        h = svc.create_hypothesis(pid, "H")
        svc.create_experiment_design(pid, hypothesis_id=h.hypothesis_id)
        svc.create_experiment_design(pid, hypothesis_id=h.hypothesis_id)
        assert len(svc.list_experiment_designs(pid, hypothesis_id=h.hypothesis_id)) == 2


class TestResearchGap:
    def test_create_and_get(self, svc, pid):
        g = svc.create_research_gap(pid, domain="d1", description="Gap A",
            evidence_covered=["s1"], evidence_missing=["s2"], severity="high")
        assert g.severity == "high"
        assert g.status == "open"
        got = svc.get_research_gap(pid, g.gap_id)
        assert got.evidence_covered == ["s1"]

    def test_empty_description_rejected(self, svc, pid):
        with pytest.raises(Exception):
            svc.create_research_gap(pid, description="")

    def test_filter_by_severity(self, svc, pid):
        svc.create_research_gap(pid, description="A", severity="high")
        svc.create_research_gap(pid, description="B", severity="low")
        assert len(svc.list_research_gaps(pid, severity="high")) == 1

    def test_filter_by_status(self, svc, pid):
        svc.create_research_gap(pid, description="A", status="open")
        svc.create_research_gap(pid, description="B", status="closed")
        assert len(svc.list_research_gaps(pid, status="open")) == 1


class TestResearchDesignView:
    def test_full_view(self, svc, pid):
        d = svc.create_study_design(pid, "D")
        svc.create_hypothesis(pid, "H", design_id=d.design_id)
        svc.create_experiment_design(pid)
        svc.create_research_gap(pid, description="G")
        view = svc.get_research_design(pid)
        assert view["counts"] == {"studyDesigns": 1, "hypotheses": 1,
                                  "experimentDesigns": 1, "researchGaps": 1}
        assert len(view["studyDesigns"][0]["hypotheses"]) == 1

    def test_empty_view(self, svc, pid):
        view = svc.get_research_design(pid)
        assert view["counts"]["studyDesigns"] == 0


class TestMigration:
    def test_v27_tables(self, store):
        for t in ["study_designs", "hypotheses", "experiment_designs", "research_gaps"]:
            row = store.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            assert row[0] == 1

    def test_idempotent(self, store):
        before = store.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        store.migrate()
        after = store.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        assert before == after
