"""RC5.1 end-to-end DAG reliability against the real DeepSeek API.

Drives the real sidecar: a parallel Literature / Methodology / Data DAG, a
downstream Writing stage that reads the upstream deliverables, and a deliberately
failing node. Verifies output isolation, real SHA256, SSE events and DAG state,
and confirms a failure is never marked as success.

Skips (never fakes) when no usable DeepSeek key can be found.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

import pytest

from tests.support.sidecar import Sidecar


def _find_deepseek_key() -> str:
    """A usable DeepSeek key: process env, then the app's DPAPI secret store."""
    env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return env_key
    root = Path(__file__).resolve().parents[2]
    live_db = root / "_rf_live_state" / "researchforge.db"
    if not live_db.is_file():
        return ""
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from runtime.sidecar.store import Store
        from runtime.security.secrets import SecretStore

        store = Store(live_db)
        key = SecretStore(store).get("llm", "api_key")
        return (key or "").strip()
    except Exception:  # noqa: BLE001 - a missing/broken store simply means skip
        return ""


DEEPSEEK_KEY = _find_deepseek_key()
pytestmark = pytest.mark.skipif(not DEEPSEEK_KEY, reason="no usable DeepSeek API key available")


def _runtime_provider():
    """The same provider object AgentRunner will use for the DAG."""
    from runtime.llm_provider import resolve_provider

    return resolve_provider()


def _provider_usable() -> bool:
    """True when the provider actually used by agents can serve a turn right now.

    The account can run out of credit or hold a stale credential mid-acceptance; that
    is an environment limit, not a harness defect. The probe MUST use the same key,
    base URL and model as AgentRunner, otherwise a working spare key makes the test
    run while the agent's real key is rejected (a false failure).
    """
    provider = _runtime_provider()
    if not provider.api_key:
        return False
    try:
        import litellm

        r = litellm.completion(
            model=f"openai/{provider.model}",
            messages=[{"role": "user", "content": "Reply with exactly: OK"}],
            api_key=provider.api_key,
            api_base=provider.base_url,
            max_tokens=8,
        )
        return bool(r and r.choices)
    except Exception:  # noqa: BLE001 - any provider error means "not usable now"
        return False


def _wait_dag(sidecar: Sidecar, dag_id: str, timeout: float = 900.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        status, run = sidecar.call("GET", f"/v1/dag/runs/{dag_id}")
        if status == 200:
            last = run
            state = run["dag"]["state"]
            if state in {"completed", "failed", "partial", "cancelled", "interrupted"}:
                return run
        time.sleep(3.0)
    raise AssertionError(f"DAG {dag_id} did not finish in time; last={last}")


def _events(sidecar: Sidecar, dag_id: str) -> list[dict]:
    status, body = sidecar.call("GET", f"/v1/dag/runs/{dag_id}/events?since=0&limit=1000")
    assert status == 200, body
    return body["events"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def sidecar(scratch_session):
    with Sidecar(
        scratch_session / "state",
        scratch_session / "projects",
        {"DEEPSEEK_API_KEY": DEEPSEEK_KEY, "RF_RESEARCH_LITERATURE": "off"},
    ) as service:
        yield service


def _nodes() -> list[dict]:
    return [
        {
            "nodeId": "lit",
            "title": "文献调研",
            "agent": "literature-agent",
            "dependsOn": [],
            "prompt": (
                "针对'基于 RAG 的企业知识库智能检索系统'方向，直接撰写一份文献综述要点并写入文件 "
                "literature_review.md（用 file_write 写入该确切路径）。内容包含：关键研究方向与代表工作、"
                "主题聚类、研究空白与挑战。不要编造具体 DOI，聚焦该领域的一般性学术综述要点，篇幅不少于 400 字。"
            ),
            "maxIterations": 12,
            "timeoutSeconds": 720,
        },
        {
            "nodeId": "method",
            "title": "研究方法",
            "agent": "methodology-agent",
            "dependsOn": [],
            "prompt": (
                "为'基于 RAG 的企业知识库智能检索系统'设计研究方法与技术架构，写入 methodology.md，"
                "包含研究问题、方法、数据来源和评估指标。"
            ),
        },
        {
            "nodeId": "data",
            "title": "数据方案",
            "agent": "data-agent",
            "dependsOn": [],
            "prompt": (
                "规划'基于 RAG 的企业知识库智能检索系统'所需的数据、来源与验证规则。"
                "用一次 file_write 将完整方案直接写入确切路径 data_plan.md，内容包含数据来源、处理步骤、"
                "质量校验规则，篇幅不少于 400 字。写入完成后立即结束，不要做其他工具调用。"
            ),
            "maxIterations": 12,
            "timeoutSeconds": 720,
        },
        {
            "nodeId": "outline",
            "title": "论文目录",
            "agent": "outline-agent",
            "dependsOn": ["lit", "method", "data"],
            "prompt": (
                "基于上游文献综述、研究方法和数据方案，生成详细的论文目录结构，写入 paper_outline.md，"
                "包含章节标题与每节内容说明。"
            ),
        },
        {
            "nodeId": "write",
            "title": "论文摘要",
            "agent": "writing-agent",
            "dependsOn": ["outline"],
            "prompt": (
                "基于论文目录和上游成果，撰写论文摘要，写入 abstract.md，语言正式、结构清晰。"
            ),
        },
    ]


def test_parallel_research_dag_produces_isolated_verified_deliverables(sidecar):
    if not _provider_usable():
        pytest.skip("DeepSeek provider is not usable right now (no balance / unavailable)")
    status, project = sidecar.call("POST", "/v1/projects", {"name": "RC5.1 e2e"})
    assert status == 200, project
    project_id = project["project"]["project_id"]
    root = Path(project["project"]["root"])

    status, started = sidecar.call(
        "POST",
        "/v1/dag/runs",
        {"projectId": project_id, "goal": "RAG 企业知识库智能检索系统", "nodes": _nodes()},
    )
    assert status == 200, started
    dag_id = started["dagId"]

    run = _wait_dag(sidecar, dag_id)
    nodes = {n["node_id"]: n for n in run["nodes"]}

    assert run["dag"]["state"] == "completed", run["dag"]
    for nid in ("lit", "method", "data", "outline", "write"):
        assert nodes[nid]["state"] == "completed", nodes[nid]

    expected_rel = {
        "lit": "workspace/agents/literature-agent/lit/literature_review.md",
        "method": "workspace/agents/methodology-agent/method/methodology.md",
        "data": "workspace/agents/data-agent/data/data_plan.md",
        "outline": "workspace/agents/outline-agent/outline/paper_outline.md",
        "write": "workspace/agents/writing-agent/write/abstract.md",
    }
    for nid, rel in expected_rel.items():
        out = nodes[nid]["output_file"]
        assert out.replace("\\", "/").endswith(rel), (nid, out)
        real = root / out.replace("\\", "/")
        assert real.is_file(), (nid, real)
        assert nodes[nid]["output_sha256"] == _sha256(real)
        assert nodes[nid]["output_bytes"] == real.stat().st_size
        text = real.read_text(encoding="utf-8")
        assert len(text.strip()) >= 40, (nid, len(text))

    events = _events(sidecar, dag_id)
    types = [e["type"] for e in events]
    for required in ("dag.started", "agent.dispatched", "agent.started", "agent.completed", "dag.completed"):
        assert required in types, types
    assert "dag.failed" not in types, types

    dispatched = [e["payload"]["nodeId"] for e in events if e["type"] == "agent.dispatched"]
    first_wave = [nid for nid in dispatched if nid in {"lit", "method", "data"}]
    assert set(first_wave) == {"lit", "method", "data"}

    completed = {
        e["payload"]["nodeId"]: e["payload"]["outputFile"]
        for e in events
        if e["type"] == "agent.completed"
    }
    for nid, rel in expected_rel.items():
        assert completed[nid].replace("\\", "/").endswith(rel), (nid, completed[nid])


def test_a_failing_node_is_never_marked_success(sidecar):
    status, project = sidecar.call("POST", "/v1/projects", {"name": "RC5.1 failure e2e"})
    assert status == 200, project
    project_id = project["project"]["project_id"]

    nodes = [
        {
            "nodeId": "nowrite",
            "title": "必然失败",
            "agent": "methodology-agent",
            "dependsOn": [],
            "prompt": (
                "Do not write any file. Reply with a one-line summary of the methodology "
                "you would follow, but do not create methodology.md or any other file."
            ),
            "maxAttempts": 1,
        }
    ]
    status, started = sidecar.call(
        "POST", "/v1/dag/runs", {"projectId": project_id, "goal": "failure check", "nodes": nodes}
    )
    assert status == 200, started
    dag_id = started["dagId"]

    run = _wait_dag(sidecar, dag_id)
    node = run["nodes"][0]
    assert node["state"] == "failed", node
    assert node["output_file"] in (None, ""), node
    assert run["dag"]["state"] == "failed", run["dag"]

    events = _events(sidecar, dag_id)
    types = [e["type"] for e in events]
    assert "agent.failed" in types, types
    assert "dag.failed" in types, types
    assert "agent.completed" not in types, types
    assert "dag.completed" not in types, types
