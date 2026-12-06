"""会话与 Agent 注册中心路由的集成测试。

启动真实 sidecar 进程，通过 HTTP 验证会话路由（创建/列表/详情/发消息/
确认计划）与 Agent 注册中心路由（列表/详情/参数校验）的 HTTP 契约。
发消息与确认计划涉及模型调用或计划存在性检查，本测试不依赖真实模型，
只验证参数校验与错误呈现路径。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOKEN = "conversation-route-token-" + "x" * 32


def _call(port: int, path: str, method: str = "GET", payload=None, token: str | None = TOKEN):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, method=method
    )
    request.add_header("X-RF-Token", token or "")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8") or "{}")


@pytest.fixture(scope="module")
def sidecar(scratch_session):
    state = scratch_session / "state"
    projects = scratch_session / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        RF_SIDECAR_TOKEN=TOKEN,
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
        PYTHONPATH=str(REPO),
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "runtime.sidecar",
            "--workspaces",
            str(REPO / "workspaces"),
            "--state-dir",
            str(state),
            "--projects-root",
            str(projects),
        ],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    first = proc.stdout.readline()
    assert first, f"sidecar did not start: {proc.stderr.read()[:2000]}"
    ticket = json.loads(first)
    try:
        yield {"port": ticket["port"], "projects": projects, "proc": proc}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()


def _new_conversation(port: int) -> dict:
    status, body = _call(port, "/v1/conversations", "POST", {"title": "路由测试对话"})
    assert status == 200, body
    return body["conversation"]


def test_conversation_create_list_and_detail(sidecar):
    port = sidecar["port"]
    conversation = _new_conversation(port)
    conversation_id = conversation["conversation_id"]

    status, body = _call(port, "/v1/conversations")
    assert status == 200
    assert any(item["conversation_id"] == conversation_id for item in body["conversations"])

    status, body = _call(port, f"/v1/conversations/{conversation_id}")
    assert status == 200
    assert body["conversation"]["conversation_id"] == conversation_id
    assert isinstance(body["conversation"]["messages"], list)


def test_conversation_detail_of_unknown_conversation_is_404(sidecar):
    port = sidecar["port"]
    status, body = _call(port, "/v1/conversations/conv_missing")
    assert status == 404


def test_send_message_rejects_empty_content(sidecar):
    port = sidecar["port"]
    conversation = _new_conversation(port)
    status, body = _call(
        port,
        f"/v1/conversations/{conversation['conversation_id']}/messages",
        "POST",
        {"content": "  "},
    )
    assert status == 400


def test_confirm_without_pending_plan_is_refused(sidecar):
    port = sidecar["port"]
    conversation = _new_conversation(port)
    status, body = _call(
        port,
        f"/v1/conversations/{conversation['conversation_id']}/confirm",
        "POST",
        {},
    )
    assert status == 400


def test_agent_registry_list_and_detail(sidecar):
    port = sidecar["port"]
    status, body = _call(port, "/v1/agents")
    assert status == 200
    agents = body["agents"]
    assert agents, "the registry must ship at least one agent"
    agent_id = agents[0]["id"]

    status, body = _call(port, f"/v1/agents/{agent_id}")
    assert status == 200
    assert body["agent"]["id"] == agent_id
    assert body["agent"]["system_instructions"]

    status, body = _call(port, "/v1/agents/unknown-agent")
    assert status == 404


def test_agent_run_validates_request_without_model(sidecar):
    port = sidecar["port"]
    status, body = _call(port, "/v1/agents")
    agent_id = body["agents"][0]["id"]

    # Empty prompt: rejected before any model call.
    status, body = _call(port, f"/v1/agents/{agent_id}/run", "POST", {"prompt": "", "projectId": "prj_x"})
    assert status == 400

    # Empty projectId: rejected before any model call.
    status, body = _call(port, f"/v1/agents/{agent_id}/run", "POST", {"prompt": "做点事", "projectId": ""})
    assert status == 400

    status, body = _call(port, "/v1/agents/unknown-agent/run", "POST", {"prompt": "做点事", "projectId": "prj_x"})
    assert status == 404
