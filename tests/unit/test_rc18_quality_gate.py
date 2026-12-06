"""RC18 unit tests: the thesis quality gate over real SQLite rows.

The gate is deterministic - no model call is involved - so every rule below is exercised
against real stored claims, sources, works and chapters.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.quality_gate import (
    BLOCKED,
    NEEDS_REVISION,
    PASS,
    QualityGateError,
    QualityGateService,
)
from runtime.thesis.service import ThesisService


@pytest.fixture()
def env(scratch):
    store = Store(Path(scratch) / "state")
    project = store.add_project("RC18 论文", str(Path(scratch) / "ws"))
    thesis = ThesisService(store)
    thesis.create(project["project_id"], "质量门禁测试论文", degree="undergraduate")
    gate = QualityGateService(store)
    return gate, thesis, store, project["project_id"]


def _fill_chapters(store, project_id):
    for chapter in store.list_thesis_chapters(project_id):
        store.save_thesis_chapter(
            project_id,
            {
                "chapter_id": chapter["chapter_id"],
                "title": chapter["title"],
                "body": "这一章有正文。",
                "order_index": chapter["order_index"],
                "version": chapter["version"] + 1,
            },
        )


def test_schema_v30_migration(env):
    _, _, store, _ = env
    assert SCHEMA_VERSION >= 30
    assert store.schema_version == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert "quality_gate_runs" in tables
    assert store.migrate() == SCHEMA_VERSION


def test_empty_thesis_needs_revision(env):
    gate, _, store, project_id = env
    result = gate.run(project_id)
    assert result["verdict"] == NEEDS_REVISION
    codes = {reason["code"] for reason in result["reasons"]}
    assert {"no_claims", "empty_chapters"} <= codes
    assert result["chapterSummary"]["empty"] > 0
    stored = store.get_quality_gate_run(project_id, result["runId"])
    assert stored["verdict"] == NEEDS_REVISION


def test_claim_without_source_blocks(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(project_id, {"text": "没有来源的论文断言"})
    result = gate.run(project_id)
    assert result["verdict"] == BLOCKED
    assert any(r["code"] == "claim_without_source" for r in result["reasons"])
    assert any(item["kind"] == "claim_without_source" for item in result["rework"])


def test_supported_claim_with_locator_can_pass(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "有来源支撑的论文断言",
            "sources": [
                {
                    "sourceId": "src_1",
                    "kind": "pdf",
                    "locator": "p.12",
                    "page": 12,
                    "quote": "原文片段",
                    "title": "某文献",
                }
            ],
        },
    )
    result = gate.run(project_id)
    assert result["verdict"] == PASS
    assert result["claimSummary"]["byStatus"]["supported"] == 1


def test_simulated_claim_never_passes(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "模拟数据得到的结论",
            "simulated": True,
            "experiment": "exp-sim-1",
            "sources": [
                {"sourceId": "s", "kind": "pdf", "locator": "p.3", "page": 3, "quote": "原文引用片段", "title": "t"}
            ],
        },
    )
    result = gate.run(project_id)
    assert result["verdict"] == NEEDS_REVISION
    assert any(r["code"] == "simulated_claim" for r in result["reasons"])


def test_locator_gap_needs_revision(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    # A legacy claim row (pre-RC6) can carry a source without a locator; the gate must catch it.
    store.save_thesis_document(
        project_id,
        "claim",
        "legacy_claim_1",
        {
            "claimId": "legacy_claim_1",
            "text": "来源缺少定位信息",
            "kind": "statement",
            "status": "partial",
            "simulated": False,
            "sources": [{"sourceId": "s2", "kind": "web", "title": "网页"}],
            "experiment": None,
            "notes": [],
        },
    )
    result = gate.run(project_id)
    assert result["verdict"] == NEEDS_REVISION
    assert any(r["code"] == "locator_gap" for r in result["reasons"])


def test_citation_mismatch_blocks(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "引用记录存在元数据冲突",
            "sources": [
                {"sourceId": "s3", "kind": "pdf", "locator": "p.1", "page": 1, "quote": "原文引用片段", "title": "t"}
            ],
        },
    )
    store.save_thesis_document(
        project_id,
        "work",
        "10.1000/bad",
        {
            "key": "10.1000/bad",
            "title": "冲突文献",
            "doi": "10.1000/bad",
            "verification": "mismatch",
            "verificationNote": "title differs",
        },
    )
    result = gate.run(project_id)
    assert result["verdict"] == BLOCKED
    assert result["citationSummary"]["mismatch"] == 1


def test_require_verified_citations_blocks_unverified(env):
    gate, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "引用尚未完成真实性核验",
            "sources": [
                {"sourceId": "s4", "kind": "pdf", "locator": "p.2", "page": 2, "quote": "原文引用片段", "title": "t"}
            ],
        },
    )
    store.save_thesis_document(
        project_id,
        "work",
        "10.1000/unverified",
        {
            "key": "10.1000/unverified",
            "title": "未核验文献",
            "doi": "10.1000/unverified",
            "verification": "unverified",
        },
    )
    assert gate.run(project_id)["verdict"] == PASS
    blocked = gate.run(project_id, require_verified_citations=True)
    assert blocked["verdict"] == BLOCKED


def test_gate_history_is_append_only(env):
    gate, thesis, store, project_id = env
    first = gate.run(project_id)
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "有来源支撑的论断",
            "sources": [
                {"sourceId": "s5", "kind": "pdf", "locator": "p.9", "page": 9, "quote": "原文引用片段", "title": "t"}
            ],
        },
    )
    second = gate.run(project_id)
    runs = gate.list_runs(project_id)
    ids = [r["runId"] for r in runs]
    assert first["runId"] in ids and second["runId"] in ids
    assert len(ids) >= 2
    assert store.get_quality_gate_run(project_id, first["runId"])["verdict"] == NEEDS_REVISION


def test_quality_threshold_and_evaluator_failure(env):
    _, thesis, store, project_id = env
    _fill_chapters(store, project_id)
    thesis.add_claim(
        project_id,
        {
            "text": "有来源支撑的论断",
            "sources": [
                {"sourceId": "s6", "kind": "pdf", "locator": "p.4", "page": 4, "quote": "原文引用片段", "title": "t"}
            ],
        },
    )
    low = QualityGateService(
        store, evaluator=lambda pid, ref: {"runId": "qr_low", "computableScore": 1.5}
    )
    assert low.run(project_id)["verdict"] == NEEDS_REVISION

    def boom(pid, ref):
        raise RuntimeError("scoring exploded")

    failing = QualityGateService(store, evaluator=boom)
    result = failing.run(project_id)
    assert result["verdict"] == PASS
    assert result["quality"] is None


def test_unknown_project_is_refused(env):
    gate, _, store, _ = env
    other = store.add_project("无论文", "ws2")
    with pytest.raises(QualityGateError):
        gate.run(other["project_id"])
