"""Token accounting: every phase must leave a ``token.usage`` event behind.

The contract declares ``token.usage``; these tests pin the accounting that
produces it, including the per-phase delta that makes one expensive turn
visible. The LLM object is a stub here on purpose — this tests *our* arithmetic
and event emission, not the SDK (that is covered by the live evidence in
``evidence/p0b_run.json``).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from runtime.adapters.openhands.adapter import AdapterConfig, OpenHandsRuntimeAdapter
from runtime.supervisor.supervisor import EventRecorder


def _metrics(prompt: int, completion: int, reasoning: int, cache_read: int, calls: int, cost: float = 0.0):
    return SimpleNamespace(
        accumulated_cost=cost,
        accumulated_token_usage=SimpleNamespace(
            prompt_tokens=prompt,
            completion_tokens=completion,
            reasoning_tokens=reasoning,
            cache_read_tokens=cache_read,
        ),
        token_usages=[object()] * calls,
    )


def _adapter(task_workspace: Path) -> OpenHandsRuntimeAdapter:
    recorder = EventRecorder("task_usage", task_workspace / "execution.log")
    config = AdapterConfig(workspace=task_workspace, model="openai/test-model", base_url="http://localhost", api_key="x")
    return OpenHandsRuntimeAdapter(config, recorder, "task_usage")


def test_usage_event_records_cumulative_and_delta(task_workspace: Path):
    adapter = _adapter(task_workspace)
    adapter.llm = SimpleNamespace(metrics=_metrics(100, 10, 4, 60, 1))

    adapter._record_usage("run_prompt")

    events = [e for e in adapter.recorder.events if e.type == "token.usage"]
    assert len(events) == 1
    payload = events[0].payload
    assert payload["prompt_tokens"] == 100
    assert payload["total_tokens"] == 110
    assert payload["llm_calls"] == 1
    assert payload["phase"] == "run_prompt"
    assert payload["delta"]["prompt_tokens"] == 100
    assert payload["cost_is_known"] is False, "litellm reports 0.0 for an unmapped model; must not look like a real cost"

    # a second phase must report only its own spend
    adapter.llm = SimpleNamespace(metrics=_metrics(300, 40, 9, 60, 3))
    adapter._record_usage("close")
    events = [e for e in adapter.recorder.events if e.type == "token.usage"]
    assert len(events) == 2
    delta = events[1].payload["delta"]
    assert delta["prompt_tokens"] == 200
    assert delta["completion_tokens"] == 30
    assert delta["llm_calls"] == 2
    assert events[1].payload["total_tokens"] == 340


def test_usage_is_not_recorded_before_the_llm_exists(task_workspace: Path):
    adapter = _adapter(task_workspace)
    adapter._record_usage("run_prompt")
    assert [e for e in adapter.recorder.events if e.type == "token.usage"] == []


def test_usage_events_survive_a_gapless_log(task_workspace: Path):
    adapter = _adapter(task_workspace)
    adapter.llm = SimpleNamespace(metrics=_metrics(10, 1, 0, 0, 1))
    adapter._record_usage("run_prompt")
    adapter._record_usage("close")
    records = adapter.recorder.events
    assert [e.seq for e in records] == list(range(1, len(records) + 1))



def test_unknown_price_is_never_reported_as_zero(task_workspace: Path):
    """P0D-07: litellm has no price mapping for this model, so cost must be None."""
    adapter = _adapter(task_workspace)
    adapter.llm = SimpleNamespace(metrics=_metrics(10, 2, 0, 0, 1, cost=0.0))

    adapter._record_usage("run_prompt")

    payload = [e for e in adapter.recorder.events if e.type == "token.usage"][0].payload
    assert payload["accumulated_cost_usd"] is None
    assert payload["cost_is_known"] is False
    assert payload["pricing_status"] == "unknown"
    assert "unknown" in payload["pricing_note"]


def test_known_price_is_reported_as_a_number(task_workspace: Path):
    adapter = _adapter(task_workspace)
    adapter.llm = SimpleNamespace(metrics=_metrics(10, 2, 0, 0, 1, cost=0.0012))

    adapter._record_usage("run_prompt")

    payload = [e for e in adapter.recorder.events if e.type == "token.usage"][0].payload
    assert payload["accumulated_cost_usd"] == 0.0012
    assert payload["cost_is_known"] is True
    assert payload["pricing_status"] == "known"
