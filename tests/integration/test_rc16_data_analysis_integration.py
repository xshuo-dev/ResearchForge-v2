"""RC16 integration tests: real datasets, real isolated execution, real artifacts."""
from __future__ import annotations
import tempfile, uuid
from pathlib import Path
import pytest


def _make():
    from runtime.sidecar.store import Store
    from runtime.thesis.data_analysis import DataAnalysisService
    root = Path(tempfile.mkdtemp())
    store = Store(root / "rf.db")
    svc = DataAnalysisService(store, project_root=lambda pid: root / "projects" / pid)
    return store, svc


CSV = b"group,score,age\nA,10,30\nA,12,32\nB,20,40\nB,22,42\nA,11,31\nB,19,39\n"


class TestDataAnalysisIntegration:
    def test_full_lifecycle(self):
        store, svc = _make()
        pid = "proj_" + uuid.uuid4().hex[:8]
        ds = svc.import_dataset(pid, "scores.csv", CSV)
        assert ds["rows_count"] == 6
        desc = svc.descriptive_statistics(pid, ds["dataset_id"])
        corr = svc.correlation(pid, ds["dataset_id"], "score", "age")
        tt = svc.t_test_independent(pid, ds["dataset_id"], "score", "group", "A", "B")
        plot = svc.plot_histogram(pid, ds["dataset_id"], "score")
        assert desc["status"] == "success"
        assert corr["status"] == "success"
        assert tt["status"] == "success"
        assert plot["status"] == "success"
        runs = svc.list_runs(pid)
        assert len(runs) == 4
        charts = svc.list_artifacts(pid)
        assert any(a["kind"] == "chart" for a in charts)

    def test_rerun_reproducible(self):
        store, svc = _make()
        pid = "proj_" + uuid.uuid4().hex[:8]
        ds = svc.import_dataset(pid, "s.csv", CSV)
        r1 = svc.run_analysis(pid, ds["dataset_id"], "result={'m': float(df['score'].mean())}")
        r2 = svc.rerun(pid, r1["run_id"])
        assert r1["reproducibility_key"] == r2["reproducibility_key"]
        assert r1["result"] == r2["result"]

    def test_error_capture(self):
        store, svc = _make()
        pid = "proj_" + uuid.uuid4().hex[:8]
        ds = svc.import_dataset(pid, "s.csv", CSV)
        run = svc.run_analysis(pid, ds["dataset_id"], "import nonexistent_module_xyz")
        assert run["status"] == "error"
        assert run["stderr"]
        assert run["result"] == {}

    def test_timeout_capture(self):
        store, svc = _make()
        pid = "proj_" + uuid.uuid4().hex[:8]
        ds = svc.import_dataset(pid, "s.csv", CSV)
        run = svc.run_analysis(pid, ds["dataset_id"], "import time\ntime.sleep(10)", timeout=1.0)
        assert run["status"] == "timeout"

    def test_project_isolation(self):
        store, svc = _make()
        p1 = "proj_" + uuid.uuid4().hex[:8]
        p2 = "proj_" + uuid.uuid4().hex[:8]
        d1 = svc.import_dataset(p1, "a.csv", CSV)
        svc.import_dataset(p2, "b.csv", CSV)
        assert len(svc.list_datasets(p1)) == 1
        assert len(svc.list_datasets(p2)) == 1
        # a run in p1 cannot see p2 dataset
        with pytest.raises(Exception):
            svc.run_analysis(p2, d1["dataset_id"], "result = 1")

    def test_migration_v28(self):
        store, _ = _make()
        assert store.schema_version >= 28
        for t in ["analysis_datasets", "analysis_runs", "analysis_artifacts"]:
            row = store.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            assert row[0] == 1
