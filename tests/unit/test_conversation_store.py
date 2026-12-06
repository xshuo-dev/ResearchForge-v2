"""会话数据层测试：迁移、会话与消息的增删改查、级联删除。"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store, StoreError


def _store(scratch: Path) -> Store:
    return Store(scratch / "db")


def test_conversation_tables_exist_in_latest_schema(scratch: Path):
    store = _store(scratch)
    try:
        assert store.schema_version == SCHEMA_VERSION
        assert store.integrity() == ["ok"]
    finally:
        store.close()


def test_conversation_crud(scratch: Path):
    store = _store(scratch)
    try:
        conversation = store.add_conversation(title="新项目讨论", project_id="prj_1", kind="research")
        conversation_id = conversation["conversation_id"]
        assert conversation["title"] == "新项目讨论"
        assert conversation["project_id"] == "prj_1"
        assert conversation["kind"] == "research"

        updated = store.update_conversation(conversation_id, title="改个标题")
        assert updated["title"] == "改个标题"
        assert updated["project_id"] == "prj_1"

        listed = store.list_conversations()
        assert [item["conversation_id"] for item in listed] == [conversation_id]

        assert store.delete_conversation(conversation_id) is True
        assert store.delete_conversation(conversation_id) is False
    finally:
        store.close()


def test_update_conversation_without_fields_only_bumps_updated_at(scratch: Path):
    store = _store(scratch)
    try:
        conversation = store.add_conversation(title="标题")
        updated = store.update_conversation(conversation["conversation_id"])
        assert updated["title"] == "标题"
        assert updated["updated_at"] >= conversation["updated_at"]
    finally:
        store.close()


def test_conversation_message_crud_and_cascade(scratch: Path):
    store = _store(scratch)
    try:
        conversation = store.add_conversation()
        conversation_id = conversation["conversation_id"]

        user_message = store.add_conversation_message(conversation_id, "user", "帮我做个项目")
        assistant_message = store.add_conversation_message(
            conversation_id, "assistant", "好的，计划如下", meta={"status": "plan_ready"}
        )

        messages = store.list_conversation_messages(conversation_id)
        assert [message["message_id"] for message in messages] == [user_message["message_id"], assistant_message["message_id"]]
        assert messages[1]["meta"] == {"status": "plan_ready"}

        assert store.delete_conversation(conversation_id) is True
        assert store.list_conversation_messages(conversation_id) == []
    finally:
        store.close()


def test_unknown_conversation_raises_store_error(scratch: Path):
    store = _store(scratch)
    try:
        with pytest.raises(StoreError):
            store.get_conversation("conv_missing")
    finally:
        store.close()


def test_migration_rollback_and_forwards_conversation_tables(scratch: Path):
    store = _store(scratch)
    try:
        assert store.migrate(to=5) == 5
        with pytest.raises(Exception):
            store.add_conversation()

        assert store.migrate() == SCHEMA_VERSION
        conversation = store.add_conversation(title="回滚后再建")
        assert store.get_conversation(conversation["conversation_id"])["title"] == "回滚后再建"
    finally:
        store.close()
