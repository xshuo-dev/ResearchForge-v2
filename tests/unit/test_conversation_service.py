"""会话服务层测试：两步式“目标解析 -> 用户确认 -> 创建真实项目”流程。

所有模型调用均使用桩函数替代，不发起真实模型请求，验证的是会话层自身的
消息持久化、计划生成、错误呈现与项目/任务创建逻辑。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.harness.conversation import ConversationError, ConversationService
from runtime.harness.orchestrator import HarnessOrchestrator
from runtime.llm_provider import ProviderConfig
from runtime.sidecar.store import Store

PLAN = {
    "projectTitle": "可信医疗问答研究",
    "researchDirection": "大语言模型在医疗问答中的可信评估",
    "discipline": "computer science",
    "degree": "master",
    "tasks": [
        {"id": "t1", "title": "文献梳理", "description": "梳理可信评估相关文献", "agent": "literature-agent", "dependsOn": []},
        {"id": "t2", "title": "方法设计", "description": "设计评估方法", "agent": "methodology-agent", "dependsOn": ["t1"]},
    ],
}


class _StubMessage:
    def __init__(self, content: str):
        self.content = content


class _StubChoice:
    def __init__(self, content: str):
        self.message = _StubMessage(content)


class _StubResponse:
    def __init__(self, content: str):
        self.choices = [_StubChoice(content)]


def _service(scratch: Path, *, plan_json: str | None = None, fail_model: bool = False):
    store = Store(scratch / "db")
    if fail_model:
        complete = lambda config, messages, *, max_tokens: (_ for _ in ()).throw(RuntimeError("模型不可用"))
    else:
        complete = lambda config, messages, *, max_tokens: _StubResponse(plan_json or json.dumps(PLAN, ensure_ascii=False))
    orchestrator = HarnessOrchestrator(
        provider_factory=lambda: ProviderConfig(name="stub", base_url="http://127.0.0.1", model="stub", key_env="STUB_KEY", api_key="stub-key"),
        complete=complete,
    )
    projects_root = scratch / "projects"
    return ConversationService(store, orchestrator, projects_root), store


def test_create_conversation_persists_title_and_kind(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation(title="我的论文", kind="research")
        fetched = store.get_conversation(conversation["conversation_id"])
        assert fetched["title"] == "我的论文"
        assert fetched["kind"] == "research"
    finally:
        store.close()


def test_send_message_stores_user_and_assistant_messages(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation()
        result = service.send_message(conversation["conversation_id"], "帮我创建一个硕士论文项目")

        assert result["status"] == "plan_ready"
        assert result["userMessage"]["role"] == "user"
        assert result["userMessage"]["content"] == "帮我创建一个硕士论文项目"
        assert result["assistantMessage"]["role"] == "assistant"
        assert result["plan"]["projectTitle"] == PLAN["projectTitle"]

        messages = store.list_conversation_messages(conversation["conversation_id"])
        assert len(messages) == 2
        assert messages[1]["meta"]["plan"]["projectTitle"] == PLAN["projectTitle"]
        assert messages[1]["meta"]["status"] == "plan_ready"
    finally:
        store.close()


def test_send_message_rejects_empty_content(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation()
        with pytest.raises(ConversationError):
            service.send_message(conversation["conversation_id"], "   ")
    finally:
        store.close()


def test_send_message_surfaces_model_failure_honestly(scratch: Path):
    service, store = _service(scratch, fail_model=True)
    try:
        conversation = service.create_conversation()
        with pytest.raises(ConversationError):
            service.send_message(conversation["conversation_id"], "帮我做项目")

        messages = store.list_conversation_messages(conversation["conversation_id"])
        assert len(messages) == 2
        assert messages[1]["role"] == "assistant"
        assert messages[1]["meta"]["status"] == "error"
        assert "模型不可用" in messages[1]["content"]
    finally:
        store.close()


def test_confirm_plan_creates_real_project_and_tasks(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation()
        service.send_message(conversation["conversation_id"], "帮我做项目")

        result = service.confirm_plan(conversation["conversation_id"])
        assert result["status"] == "created"
        assert result["project"]["name"] == PLAN["projectTitle"]
        assert len(result["tasks"]) == 2
        assert result["tasks"][0]["agent"] == "literature-agent"
        assert result["tasks"][1]["dependsOn"] == ["t1"]

        project_id = result["project"]["project_id"]
        assert store.get_project(project_id)["name"] == PLAN["projectTitle"]
        assert store.get_conversation(conversation["conversation_id"])["project_id"] == project_id

        messages = store.list_conversation_messages(conversation["conversation_id"])
        assert messages[-1]["meta"]["status"] == "created"
        assert messages[-1]["meta"]["projectId"] == project_id
    finally:
        store.close()


def test_confirm_plan_without_pending_plan_is_refused(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation()
        with pytest.raises(ConversationError):
            service.confirm_plan(conversation["conversation_id"])
    finally:
        store.close()


def test_confirm_plan_recovers_plan_from_latest_assistant_message(scratch: Path):
    service, store = _service(scratch)
    try:
        conversation = service.create_conversation()
        service.send_message(conversation["conversation_id"], "帮我做项目")

        result = service.confirm_plan(conversation["conversation_id"])
        assert result["status"] == "created"
        assert result["project"]["name"] == PLAN["projectTitle"]
    finally:
        store.close()


def test_confirm_plan_without_projects_root_is_refused(scratch: Path):
    store = Store(scratch / "db")
    try:
        complete = lambda config, messages, *, max_tokens: _StubResponse(json.dumps(PLAN, ensure_ascii=False))
        orchestrator = HarnessOrchestrator(
            provider_factory=lambda: ProviderConfig(name="stub", base_url="http://127.0.0.1", model="stub", key_env="STUB_KEY", api_key="stub-key"),
            complete=complete,
        )
        service = ConversationService(store, orchestrator, projects_root=None)
        conversation = service.create_conversation()
        service.send_message(conversation["conversation_id"], "帮我做项目")
        with pytest.raises(ConversationError):
            service.confirm_plan(conversation["conversation_id"])
    finally:
        store.close()
