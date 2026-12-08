"""plan_stream: token-level streaming over the orchestrator contract (offline)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.harness.orchestrator import HarnessOrchestrator, OrchestratorError
from runtime.llm_provider import ProviderConfig
from runtime.harness.plan_stream import plan_stream


class _StreamEvent:
    def __init__(self, text: str) -> None:
        self.choices = [SimpleNamespace(delta=SimpleNamespace(content=text))]


class _FakeStream:
    def __init__(self, pieces: list[str]) -> None:
        self._pieces = pieces

    def __iter__(self):
        return iter(_StreamEvent(piece) for piece in self._pieces)


def _orchestrator_with_stream(pieces: list[str], *, fail: bool = False) -> HarnessOrchestrator:
    config = ProviderConfig(
        name="deepseek",
        base_url="https://example.invalid",
        model="deepseek-flash",
        key_env="DEEPSEEK_API_KEY",
        api_key="sk-test-key",
        key_source="test",
    )

    def fake_complete(config, messages, *, max_tokens, stream=False, **kwargs):
        if fail:
            raise RuntimeError("socket exploded mid-stream")
        assert stream is True
        return _FakeStream(pieces)

    return HarnessOrchestrator(provider_factory=lambda: config, complete=fake_complete)


PLAN_PIECES = [
    '{"projectTitle": "Streaming Plan", "goals": ["g1"], ',
    '"tasks": [{"id": "t1", "title": "First"}], ',
    '"researchQuestions": ["q1"]}',
]


def test_plan_stream_emits_tokens_and_returns_same_plan():
    orch = _orchestrator_with_stream(PLAN_PIECES)
    seen: list[str] = []
    plan = plan_stream(orch, "build me a plan", on_token=seen.append)

    assert seen, "on_token must fire for streamed deltas"
    assert "".join(seen) == "".join(PLAN_PIECES)
    assert plan.projectTitle == "Streaming Plan"
    assert [task.id for task in plan.tasks] == ["t1"]
    assert plan.goals == ["g1"]


def test_plan_stream_matches_non_streaming_plan():
    orch = _orchestrator_with_stream(PLAN_PIECES)
    streamed = plan_stream(orch, "goal", on_token=lambda _: None)

    text = "".join(PLAN_PIECES)
    classic = orch._build_plan_from_json(orch._parse_json(text))
    assert streamed.describe() == classic.describe()


def test_plan_stream_surfaces_real_stream_errors():
    orch = _orchestrator_with_stream([], fail=True)
    with pytest.raises(OrchestratorError, match="socket exploded"):
        plan_stream(orch, "goal", on_token=lambda _: None)


def test_plan_stream_rejects_empty_goal():
    orch = _orchestrator_with_stream(PLAN_PIECES)
    with pytest.raises(OrchestratorError, match="must not be empty"):
        plan_stream(orch, "   ", on_token=lambda _: None)


def test_plan_stream_tolerates_a_broken_ui_callback():
    """A slow or throwing UI must never abort the model call."""
    orch = _orchestrator_with_stream(PLAN_PIECES)
    calls: list[str] = []

    def bad_token(_text: str) -> None:
        calls.append("x")
        raise RuntimeError("ui is slow")

    plan = plan_stream(orch, "goal", on_token=bad_token)
    assert len(calls) == len(PLAN_PIECES)
    assert plan.projectTitle == "Streaming Plan"
