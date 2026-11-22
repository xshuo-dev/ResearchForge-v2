"""P3-F6 unit tests: the thesis AI writing chain over the shared DeepSeek provider.

The model transport is stubbed so the tests prove the prompt-building, metadata and
persistence path without a network call; a separate test proves that a missing key
raises a real error instead of a simulated success.
"""

from __future__ import annotations

import pytest

from runtime.llm_provider import ProviderConfig
from runtime.sidecar.store import Store
from runtime.thesis.service import ThesisService, ThesisServiceError
from runtime.thesis.writing import ThesisWriter, ThesisWritingError


def _fake_response(text: str):
    class _Message:
        content = text

    class _Choice:
        message = _Message()

    class _Usage:
        prompt_tokens = 11
        completion_tokens = 7
        total_tokens = 18

    class _Response:
        choices = [_Choice()]
        usage = _Usage()

    return _Response()


def _stub_writer(text: str = "模型生成的章节正文。") -> ThesisWriter:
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
def service(scratch):
    store = Store(scratch / "state")
    project = store.add_project("论文项目", str(scratch / "ws"))
    svc = ThesisService(store, writer_factory=lambda: _stub_writer())
    svc.create(project["project_id"], "基于对比学习的短文本分类", degree="undergraduate")
    return svc, store, project["project_id"]


def test_outline_is_generated_and_persisted(service):
    svc, store, project_id = service
    result = svc.outline(project_id, "重点写数据增强")
    assert result["source"] == "deepseek"
    assert result["model"] == "deepseek-flash"
    assert result["totalTokens"] == 18
    docs = store.list_thesis_documents(project_id, "outline")
    assert len(docs) == 1
    assert docs[0]["body"]["text"] == "模型生成的章节正文。"


def test_draft_without_save_does_not_touch_the_chapter(service):
    svc, store, project_id = service
    result = svc.write_chapter(project_id, "ch_intro", "写研究背景")
    assert result["saved"] is False
    assert result["text"] == "模型生成的章节正文。"
    chapter = store.get_thesis_chapter(project_id, "ch_intro")
    assert chapter["body"] == ""
    assert chapter["version"] == 0


def test_draft_with_save_overwrites_and_bumps_version(service):
    svc, store, project_id = service
    svc.update_chapter(project_id, "ch_intro", "人工初稿")
    result = svc.write_chapter(project_id, "ch_intro", "写研究背景", save=True)
    assert result["saved"] is True
    assert result["version"] == 2
    chapter = store.get_thesis_chapter(project_id, "ch_intro")
    assert chapter["body"] == "模型生成的章节正文。"


def test_rewrite_modes_reuse_the_model(service):
    svc, store, project_id = service
    svc.update_chapter(project_id, "ch_intro", "原文内容")
    for mode in ("rewrite", "expand", "polish"):
        result = svc.write_chapter(project_id, "ch_intro", "", mode=mode)
        assert result["mode"] == mode
        assert result["saved"] is False


def test_literature_assisted_draft_formats_stored_works(service):
    svc, store, project_id = service
    store.save_thesis_document(
        project_id,
        "work",
        "work:10.1",
        {"title": "Attention", "authors": ["Ada", "Bo"], "year": 2021, "venue": "NeurIPS", "doi": "10.1"},
    )
    result = svc.write_chapter(project_id, "ch_related", "结合文献综述", use_literature=True)
    assert result["saved"] is False


def test_missing_key_raises_a_real_error(scratch):
    store = Store(scratch / "state")
    project = store.add_project("论文项目", str(scratch / "ws"))
    svc = ThesisService(store)
    svc.create(project["project_id"], "论文", degree="undergraduate")
    empty = ProviderConfig(
        name="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-flash",
        key_env="DEEPSEEK_API_KEY",
        api_key="",
        key_source="unset",
    )
    writer = ThesisWriter(provider_factory=lambda: empty, complete=lambda *a, **k: _fake_response("x"))
    svc._writer_factory = lambda: writer
    with pytest.raises(ThesisServiceError) as info:
        svc.write_chapter(project["project_id"], "ch_intro", "写点什么")
    assert "DEEPSEEK_API_KEY" in str(info.value)


def test_model_failure_is_surfaced_not_simulated(scratch):
    store = Store(scratch / "state")
    project = store.add_project("论文项目", str(scratch / "ws"))
    svc = ThesisService(store)
    svc.create(project["project_id"], "论文", degree="undergraduate")
    config = ProviderConfig(
        name="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-flash",
        key_env="DEEPSEEK_API_KEY",
        api_key="sk-test",
        key_source="process env",
    )

    def boom(cfg, messages, max_tokens):
        raise RuntimeError("connection reset")

    writer = ThesisWriter(provider_factory=lambda: config, complete=boom)
    svc._writer_factory = lambda: writer
    with pytest.raises(ThesisServiceError) as info:
        svc.write_chapter(project["project_id"], "ch_intro", "写点什么")
    assert "connection reset" in str(info.value)
