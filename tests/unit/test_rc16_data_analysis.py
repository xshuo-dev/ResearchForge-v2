"""RC16 Data Analysis engine unit tests (real Store + real subprocess execution)."""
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


@pytest.fixture()
def env():
    return _make()


@pytest.fixture()
def pid():
    return "proj_" + uuid.uuid4().hex[:8]


class TestImport:
    def test_import_csv(self, env, pid):
        store, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        assert ds["rows_count"] == 6
        assert ds["columns"] == ["group", "score", "age"]
        assert len(ds["sha256"]) == 64
        assert Path(ds["path"]).exists()

    def test_unsupported_kind(self, env, pid):
        _, svc = env
        with pytest.raises(Exception):
            svc.import_dataset(pid, "d.bin", b"\x00\x01")

    def test_empty_data(self, env, pid):
        _, svc = env
        with pytest.raises(Exception):
            svc.import_dataset(pid, "d.csv", b"")

    def test_unparseable_rejected_no_row(self, env, pid):
        store, svc = env
        with pytest.raises(Exception):
            svc.import_dataset(pid, "bad.csv", b"\x00\xff\x00garbage\x00")
        assert store.list_analysis_datasets(pid) == []

    def test_project_isolation(self, env):
        _, svc = env
        p1 = "proj_" + uuid.uuid4().hex[:8]
        p2 = "proj_" + uuid.uuid4().hex[:8]
        svc.import_dataset(p1, "a.csv", CSV)
        svc.import_dataset(p2, "b.csv", CSV)
        assert len(svc.list_datasets(p1)) == 1
        assert len(svc.list_datasets(p2)) == 1


class TestExecution:
    def test_success_result(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.run_analysis(pid, ds["dataset_id"], "result = {'mean': float(df['score'].mean())}")
        assert run["status"] == "success"
        assert run["result"]["mean"] == pytest.approx(15.6666, rel=1e-3)

    def test_error_status(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.run_analysis(pid, ds["dataset_id"], "raise ValueError('boom')")
        assert run["status"] == "error"
        assert "boom" in run["stderr"]

    def test_timeout_status(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.run_analysis(pid, ds["dataset_id"], "while True:\n    pass", timeout=1.0)
        assert run["status"] == "timeout"

    def test_missing_dataset(self, env, pid):
        _, svc = env
        with pytest.raises(Exception):
            svc.run_analysis(pid, "nope", "result = 1")

    def test_empty_code(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        with pytest.raises(Exception):
            svc.run_analysis(pid, ds["dataset_id"], "   ")

    def test_reproducibility_key(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        code = "result = {'n': int(len(df))}"
        r1 = svc.run_analysis(pid, ds["dataset_id"], code)
        r2 = svc.rerun(pid, r1["run_id"])
        assert r1["reproducibility_key"] == r2["reproducibility_key"]
        assert r1["code_sha256"] == r2["code_sha256"]

    def test_artifact_chart(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.plot_histogram(pid, ds["dataset_id"], "score")
        assert run["status"] == "success"
        arts = svc.list_artifacts(pid, run_id=run["run_id"])
        assert any(a["kind"] == "chart" and a["path"].endswith(".png") for a in arts)
        assert all(len(a["sha256"]) == 64 for a in arts)


class TestStatistics:
    def test_descriptive(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.descriptive_statistics(pid, ds["dataset_id"], ["score"])
        assert run["status"] == "success"
        assert "score" in run["result"]

    def test_correlation(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.correlation(pid, ds["dataset_id"], "score", "age")
        assert run["status"] == "success"
        assert -1.0 <= run["result"]["pearson"] <= 1.0

    def test_t_test(self, env, pid):
        _, svc = env
        ds = svc.import_dataset(pid, "d.csv", CSV)
        run = svc.t_test_independent(pid, ds["dataset_id"], "score", "group", "A", "B")
        assert run["status"] == "success"
        assert 0.0 <= run["result"]["p_value"] <= 1.0
        assert run["result"]["n_a"] == 3
        assert run["result"]["n_b"] == 3


class TestMigration:
    def test_v28_tables(self, env):
        store, _ = env
        for t in ["analysis_datasets", "analysis_runs", "analysis_artifacts"]:
            row = store.conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            assert row[0] == 1

    def test_idempotent(self, env):
        store, _ = env
        before = store.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        store.migrate()
        after = store.conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        assert before == after
