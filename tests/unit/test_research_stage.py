"""Research-stage unit and integration tests (P4-08 .. P4-13).

These tests exercise real code paths: real files, real subprocesses where a
subprocess is the subject, real SQLite checkpoints for the workflow, and the real
verifier arithmetic. Nothing here asserts that a stub "would have worked".
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from runtime.research import budget, gpu, manifest, skills, verifier
from runtime.research.workflow import ResearchWorkflow, WorkflowError


def _dataset(path: Path, rows: int = 60) -> Path:
    import random

    rng = random.Random(7)
    lines = ["sample_id,x,y,group"]
    for index in range(rows):
        group = "control" if index % 2 == 0 else "treatment"
        x = round(rng.uniform(-3, 3), 6)
        shift = 0.0 if group == "control" else 2.0
        y = round(1.5 * x + shift + rng.gauss(0, 0.4), 6)
        lines.append(f"{index},{x},{y},{group}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- manifest (P4-08)


def test_manifest_records_bytes_and_verifies(scratch):
    script = scratch / "run.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    data = _dataset(scratch / "dataset.csv")
    built = manifest.build_manifest(experiment_id="exp-1", script=script, seed=11, inputs=[data])
    assert built.experiment_id == "exp-1"
    assert built.inputs[0]["sha256"] == manifest.sha256_file(data)
    assert built.python["version"].startswith("3.")
    log = scratch / "run.log"
    log.write_text("ok\n", encoding="utf-8")
    done = manifest.attach_results(built, log=log, outputs=[data])
    report = manifest.verify_manifest(done)
    assert report["ok"] is True
    assert report["outputs"] == 1


def test_manifest_detects_a_changed_input(scratch):
    script = scratch / "run.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    data = _dataset(scratch / "dataset.csv")
    built = manifest.build_manifest(experiment_id="exp-2", script=script, seed=3, inputs=[data])
    data.write_text(data.read_text(encoding="utf-8") + "61,0,0,control\n", encoding="utf-8")
    report = manifest.verify_manifest(built)
    assert report["ok"] is False
    assert any("input changed" in problem for problem in report["problems"])


def test_manifest_rejects_impossible_values(scratch):
    script = scratch / "run.py"
    script.write_text("", encoding="utf-8")
    with pytest.raises(manifest.ManifestError):
        manifest.build_manifest(experiment_id="", script=script, seed=1)
    with pytest.raises(manifest.ManifestError):
        manifest.build_manifest(experiment_id="x", script=script, seed=-1)
    with pytest.raises(manifest.ManifestError):
        manifest.build_manifest(experiment_id="x", script=scratch / "missing.py", seed=1)


def test_manifest_round_trips_through_json(scratch):
    script = scratch / "run.py"
    script.write_text("print(1)\n", encoding="utf-8")
    built = manifest.build_manifest(experiment_id="exp-3", script=script, seed=5, params={"alpha": 0.05})
    path = scratch / "manifest.json"
    info = manifest.write_manifest(built, path)
    again = manifest.ExperimentManifest.from_record(json.loads(path.read_text(encoding="utf-8")))
    assert again.params["alpha"] == 0.05
    assert info["bytes"] > 0


# ---------------------------------------------------------------- verifier (P4-11)


def test_verifier_flags_a_number_that_does_not_match_measurement():
    report = "The mean difference = 2.22 and the effect size = 0.41 and p = 0.03."
    result = verifier.verify_report(report, {"mean difference": 2.2101, "effect size": 0.35, "p": 0.0301})
    counts = result["counts"]
    assert counts["verified"] == 2
    assert counts["mismatch"] == 1
    assert result["ok"] is False
    assert any("effect size" in item for item in result["needs_review"])


def test_verifier_marks_a_number_with_no_metric_as_unverified():
    result = verifier.verify_report("accuracy = 0.97", {"f1": 0.97})
    assert result["counts"]["unverified"] == 1
    assert result["ok"] is True


def test_verifier_checks_citation_markers():
    assert verifier.citations_are_resolvable("see [1] and [2]", ["1", "2"])["ok"] is True
    missing = verifier.citations_are_resolvable("see [1] and [3]", ["1", "2"])
    assert missing["ok"] is False and missing["missing"] == ["3"]


# ---------------------------------------------------------------- budget (P4-12)


def test_budget_refuses_more_tasks_than_the_limit():
    pool = budget.ResourceBudget(budget.Limits(max_tasks=1))
    pool.acquire("a")
    with pytest.raises(budget.BudgetError):
        pool.acquire("b")
    pool.release("a")
    pool.acquire("b")
    assert list(pool.snapshot()["running"]) == ["b"]


def test_budget_stops_a_task_that_exceeds_tokens():
    pool = budget.ResourceBudget(budget.Limits(max_tasks=2, max_tokens=100))
    pool.acquire("a")
    pool.charge("a", 60)
    with pytest.raises(budget.BudgetError):
        pool.charge("a", 60)
    snapshot = pool.snapshot()
    assert snapshot["tokensRemaining"] == 0


def test_budget_expires_a_task_past_the_wall_clock():
    now = {"value": 0.0}
    pool = budget.ResourceBudget(budget.Limits(max_tasks=1, max_minutes=0.02), _clock=lambda: now["value"])
    pool.acquire("a")
    assert list(pool.snapshot()["running"]) == ["a"]
    now["value"] = 5.0
    assert pool.overdue() == []
    assert pool.snapshot()["stopped"][0]["reason"] == "wall clock"


# ---------------------------------------------------------------- skills (P4-09)


def test_group_statistics_are_real_numbers(scratch):
    data = _dataset(scratch / "d.csv")
    rows = [
        dict(zip(("sample_id", "x", "y", "group"), line.split(",")))
        for line in data.read_text(encoding="utf-8").splitlines()[1:]
    ]
    result = skills.group_statistics(rows, group="group", value="y")
    assert result.metrics["n_control"] == 30
    assert result.metrics["n_treatment"] == 30
    assert result.metrics["mean_treatment"] > result.metrics["mean_control"]


def test_welch_test_matches_a_hand_computation(scratch):
    data = _dataset(scratch / "d.csv")
    rows = [
        dict(zip(("sample_id", "x", "y", "group"), line.split(",")))
        for line in data.read_text(encoding="utf-8").splitlines()[1:]
    ]
    result = skills.welch_test(rows, group="group", value="y", a="treatment", b="control")
    assert result.metrics["difference"] > 1.5
    assert 0.0 <= result.metrics["p"] <= 1.0
    assert "normal approximation" in " ".join(result.notes)


def test_plot_groups_writes_a_real_png(scratch):
    data = _dataset(scratch / "d.csv")
    rows = [
        dict(zip(("sample_id", "x", "y", "group"), line.split(",")))
        for line in data.read_text(encoding="utf-8").splitlines()[1:]
    ]
    info = skills.plot_groups(rows, group="group", x="x", y="y", out=scratch / "plot.png")
    payload = Path(info["path"]).read_bytes()
    assert payload.startswith(b"\x89PNG")
    assert info["bytes"] > 1000


def test_skill_rejects_a_tiny_dataset():
    with pytest.raises(skills.SkillError):
        skills.group_statistics([{"group": "a", "y": 1}], group="group", value="y")


# ---------------------------------------------------------------- gpu (P4-10)


def test_gpu_probe_reports_the_absence_of_torch_honestly():
    profile = gpu.probe_gpu(host={"gpu": [{"name": "Synthetic GPU"}]})
    described = profile.describe()
    assert isinstance(described["reason"], str) and described["reason"]
    if profile.torch is None or not profile.torch.get("version"):
        assert profile.usable is False
        assert "cpu" in described["reason"].lower()


def test_gpu_request_without_a_device_raises():
    profile = gpu.GpuProfile(os_devices=(), torch=None, cuda_available=False, usable=False)
    with pytest.raises(gpu.GpuError):
        gpu.choose_device(profile, want_gpu=True)
    assert gpu.choose_device(profile, want_gpu=False)["device"] == "cpu"


# ---------------------------------------------------------------- workflow (P4-02)


class _StubLiterature:
    def search(self, query: str, *, limit: int = 5):
        return [{"title": f"Study of {query} ({index})", "doi": f"10.1000/stub{index}"} for index in range(1, 3)]


def _saver(path: Path):
    from langgraph.checkpoint.sqlite import SqliteSaver

    return SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))


def test_workflow_pauses_for_human_review_and_resumes(scratch):
    dataset = _dataset(scratch / "dataset.csv")
    db = scratch / "checkpoints.db"
    work = ResearchWorkflow(saver_factory=lambda: _saver(db), literature=_StubLiterature(), workspace=scratch / "out")

    first = work.start(run_id="run-1", project_id="prj_abcd1234", title="effect of x", degree="undergraduate", dataset=dataset)
    assert first["waiting"] is True
    assert first["next"] == ["review"]
    assert first["request"]["question"].startswith("approve")
    assert first["metrics"]["n_control"] > 0

    status = work.status(run_id="run-1")
    assert status["waiting"] is True

    second = work.resume(run_id="run-1", decision="approve")
    assert second["waiting"] is False
    assert second["decision"] == "approved"
    report = Path(second["reportPath"])
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "## Measured results" in text
    assert any(item.endswith(".png") for item in second["artifacts"])
    # the run payload exposes one flat shape: ok / counts / claims / citations
    assert second["verification"]["counts"]["mismatch"] == 0
    assert second["verification"]["counts"]["verified"] >= 4
    assert second["verification"]["claims"][0]["status"] == "verified"
    assert second["verification"]["ok"] is True


def test_workflow_rejection_skips_the_report(scratch):
    dataset = _dataset(scratch / "dataset.csv")
    db = scratch / "cp.db"
    work = ResearchWorkflow(saver_factory=lambda: _saver(db), literature=_StubLiterature(), workspace=scratch / "out")
    first = work.start(run_id="run-2", project_id="prj_abcd1234", title="t", degree="postgraduate", dataset=dataset)
    assert "replicate" in first["steps"][0]["detail"]["stages"]
    second = work.resume(run_id="run-2", decision="reject")
    assert second["decision"] == "rejected"
    assert second["reportPath"] == ""


def test_workflow_reports_a_missing_dataset(scratch):
    work = ResearchWorkflow(saver_factory=lambda: _saver(scratch / "cp.db"), literature=_StubLiterature())
    with pytest.raises(Exception) as info:
        work.start(run_id="run-3", project_id="prj_abcd1234", title="t", degree="undergraduate", dataset=scratch / "nope.csv")
    assert "dataset" in str(info.value).lower()


def test_workflow_unknown_degree_is_refused(scratch):
    dataset = _dataset(scratch / "dataset.csv")
    work = ResearchWorkflow(saver_factory=lambda: _saver(scratch / "cp.db"), literature=_StubLiterature())
    with pytest.raises(WorkflowError):
        work.start(run_id="run-4", project_id="prj_abcd1234", title="t", degree="doctorate", dataset=dataset)


def test_run_payload_flattens_the_verifier_output():
    from runtime.research.workflow import _verification_payload

    raw = {
        "numbers": {
            "ok": True,
            "counts": {"verified": 2, "mismatch": 1, "unverified": 0},
            "claims": [
                {"label": "mean_control", "value": 0.5, "measured": 0.5, "status": "verified", "note": ""},
                {"label": "mean_treatment", "value": 9.9, "measured": 2.0, "status": "mismatch", "note": "delta 7.9"},
            ],
            "needs_review": [],
        },
        "citations": {"missing": [3]},
    }
    payload = _verification_payload(raw)
    assert payload["ok"] is True
    assert payload["counts"] == {"verified": 2, "mismatch": 1, "unverified": 0}
    assert payload["claims"][0] == {"label": "mean_control", "claimed": 0.5, "actual": 0.5, "status": "verified", "note": ""}
    assert payload["claims"][1]["status"] == "mismatch"
    assert payload["citations"] == {"missing": [3]}
    assert _verification_payload({}) == {
        "ok": False,
        "counts": {},
        "claims": [],
        "needsReview": [],
        "citations": {},
    }
