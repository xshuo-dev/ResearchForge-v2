"""RC17 unit tests: thesis writing engine - version history, writing runs, PDF export.

Every test uses a real SQLite store and the real ThesisService; the model transport is
stubbed at the service boundary (the same convention as tests/unit/test_thesis_writing.py),
so these are offline tests and are reported separately from real model calls.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from runtime.llm_provider import ProviderConfig
from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.service import ThesisService, ThesisServiceError
from runtime.thesis.writing import ThesisWriter


def _fake_response(text: str):
    class _Message:
        content = text

    class _Choice:
        message = _Message()

    class _Usage:
        prompt_tokens = 13
        completion_tokens = 21
        total_tokens = 34

    class _Response:
        choices = [_Choice()]
        usage = _Usage()

    return _Response()


def _stub_writer(text: str) -> ThesisWriter:
    config = ProviderConfig(
        name="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-flash",
        key_env="DEEPSEEK_API_KEY",
        api_key="sk-test",
        key_source="process env",
    )

    def complete(cfg, messages, max_tokens):
        return _fake_response(text)

    return ThesisWriter(provider_factory=lambda: config, complete=complete)


@pytest.fixture()
def env(scratch):
    store = Store(Path(scratch) / "state")
    project = store.add_project("RC17 论文项目", str(Path(scratch) / "ws"))
    svc = ThesisService(store, writer_factory=lambda: _stub_writer("生成的正文第一版。"))
    svc.create(project["project_id"], "证据图辅助的论文写作", degree="postgraduate")
    return svc, store, project["project_id"]


def test_schema_v29_migration_creates_writing_tables(env):
    _, store, _ = env
    assert SCHEMA_VERSION >= 29
    assert store.schema_version == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert {"thesis_chapter_versions", "thesis_writing_runs"} <= tables


def test_migration_is_idempotent(env):
    _, store, _ = env
    assert store.migrate() == SCHEMA_VERSION
    assert store.migrate() == SCHEMA_VERSION


def test_outline_records_a_writing_run(env):
    svc, store, project_id = env
    svc.outline(project_id, "围绕证据链展开")
    runs = store.list_thesis_writing_runs(project_id)
    assert len(runs) == 1
    run = runs[0]
    assert run["kind"] == "outline"
    assert run["model"] == "deepseek-flash"
    assert run["total_tokens"] == 34
    assert run["saved"] == 0
    assert run["output_sha256"] == hashlib.sha256("生成的正文第一版。".encode()).hexdigest()


def test_preview_does_not_touch_chapter_or_versions(env):
    svc, store, project_id = env
    result = svc.write_chapter(project_id, "ch_intro", "写引言")
    assert result["saved"] is False
    chapter = store.get_thesis_chapter(project_id, "ch_intro")
    assert chapter["body"] == "" and chapter["version"] == 0
    assert store.list_thesis_chapter_versions(project_id, "ch_intro") == []
    runs = store.list_thesis_writing_runs(project_id, chapter_id="ch_intro")
    assert len(runs) == 1 and runs[0]["saved"] == 0


def test_save_appends_version_history_and_bumps_version(env):
    svc, store, project_id = env
    result = svc.write_chapter(project_id, "ch_intro", "写引言", save=True)
    assert result["saved"] is True
    chapter = store.get_thesis_chapter(project_id, "ch_intro")
    assert chapter["body"] == "生成的正文第一版。"
    assert chapter["version"] == 1
    versions = store.list_thesis_chapter_versions(project_id, "ch_intro")
    assert [v["version"] for v in versions] == [0, 1]
    assert versions[0]["created_by"] == "before_ai_save"
    assert versions[1]["created_by"] == "ai:draft"
    runs = store.list_thesis_writing_runs(project_id, chapter_id="ch_intro")
    assert len(runs) == 1 and runs[0]["saved"] == 1


def test_second_save_keeps_full_history(env):
    svc, store, project_id = env
    svc.write_chapter(project_id, "ch_intro", "写引言", save=True)
    svc._writer_factory = lambda: _stub_writer("生成的正文第二版。")
    svc.write_chapter(project_id, "ch_intro", "再写一版", mode="rewrite", save=True)
    versions = store.list_thesis_chapter_versions(project_id, "ch_intro")
    assert [v["version"] for v in versions] == [0, 1, 1, 2]
    bodies = [
        store.get_thesis_chapter_version(project_id, v["version_id"])["body"]
        for v in versions
    ]
    assert bodies[-1] == "生成的正文第二版。"
    assert bodies[-3] == "生成的正文第一版。"
    assert store.get_thesis_chapter(project_id, "ch_intro")["version"] == 2


def test_restore_appends_a_new_version(env):
    svc, store, project_id = env
    svc.write_chapter(project_id, "ch_intro", "写引言", save=True)
    svc._writer_factory = lambda: _stub_writer("生成的正文第二版。")
    svc.write_chapter(project_id, "ch_intro", "再写一版", mode="rewrite", save=True)
    versions = store.list_thesis_chapter_versions(project_id, "ch_intro")
    first = [
        v
        for v in versions
        if store.get_thesis_chapter_version(project_id, v["version_id"])["body"]
        == "生成的正文第一版。"
    ][0]
    restored = svc.restore_chapter_version(project_id, "ch_intro", first["version_id"])
    assert restored["restoredFrom"] == first["version_id"]
    assert restored["body"] == "生成的正文第一版。"
    assert store.get_thesis_chapter(project_id, "ch_intro")["body"] == "生成的正文第一版。"
    after = store.list_thesis_chapter_versions(project_id, "ch_intro")
    assert len(after) == len(versions) + 2
    assert after[-1]["created_by"].startswith("restore:")


def test_restore_rejects_a_version_of_another_chapter(env):
    svc, store, project_id = env
    svc.write_chapter(project_id, "ch_intro", "写引言", save=True)
    version = store.list_thesis_chapter_versions(project_id, "ch_intro")[-1]
    with pytest.raises(ThesisServiceError):
        svc.restore_chapter_version(project_id, "ch_method", version["version_id"])


def test_pdf_export_writes_a_real_pdf(env):
    svc, store, project_id = env
    svc.write_chapter(project_id, "ch_intro", "写引言", save=True)
    result = svc.export(project_id, stem="rc17_pdf", format="pdf")
    assert result["format"] == "pdf"
    assert result["fallback"] is False
    path = Path(result["path"])
    assert path.exists() and path.suffix == ".pdf"
    payload = path.read_bytes()
    assert payload.startswith(b"%PDF")
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
    assert result["sha256OnDisk"] == result["sha256"]
    assert result["bytes"] == len(payload)


def test_unknown_export_format_is_refused(env):
    svc, _, project_id = env
    with pytest.raises(ThesisServiceError):
        svc.export(project_id, format="latex")


def test_writing_runs_require_an_existing_workspace(env):
    svc, store, _ = env
    other = store.add_project("无论文项目", "ws2")
    with pytest.raises(ThesisServiceError):
        svc.writing_runs(other["project_id"])
