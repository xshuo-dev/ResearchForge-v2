"""Direct tests for DagScheduler.validate's graph rules.

The end-to-end DAG behaviour has its own suite (test_rc5_harness_reliability); what was
missing is the validation contract itself - the four refusals that keep a malformed
plan from ever reaching the runner. Every rule is exercised here in isolation, so a
regression points at the rule, not at whatever a full run happened to do.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from runtime.harness.agent_registry import AgentDefinition, AgentRegistry
from runtime.harness.dag_scheduler import DagNode, DagScheduler
from runtime.sidecar.store import Store


@pytest.fixture()
def store(scratch: Path) -> Store:
    instance = Store(scratch / "rf.db")
    instance.migrate()
    yield instance
    instance.close()


@pytest.fixture()
def registry() -> AgentRegistry:
    """A registry holding just enough of an AgentDefinition for require() to pass."""
    instance = AgentRegistry()
    for agent_id in ("literature-agent", "data-agent", "methodology-agent", "writing-agent"):
        instance.register(
            AgentDefinition(
                id=agent_id,
                name=agent_id,
                role="tester",
                system_instructions="",
                supported_tasks=[],
                allowed_tools=[],
                model_preference="",
                input_schema={},
                output_schema={},
                execution_policy="auto",
                timeout_seconds=600,
                retry_policy={},
            )
        )
    return instance


def _scheduler(store: Store, registry: AgentRegistry) -> DagScheduler:
    return DagScheduler(store, agent_runner=None, registry=registry)


def node(node_id: str, agent: str = "literature-agent", depends_on: list[str] | None = None) -> DagNode:
    return DagNode(node_id=node_id, title=node_id.upper(), agent=agent, depends_on=depends_on or [])


# -- happy paths -------------------------------------------------------------


def test_accepts_a_linear_chain(store: Store, registry: AgentRegistry):
    _scheduler(store, registry).validate([node("a"), node("b", depends_on=["a"]), node("c", depends_on=["b"])])


def test_accepts_a_diamond_with_no_cycle(store: Store, registry: AgentRegistry):
    _scheduler(store, registry).validate(
        [
            node("a"),
            node("b", depends_on=["a"]),
            node("c", depends_on=["a"]),
            node("d", depends_on=["b", "c"]),
        ]
    )


def test_accepts_independent_roots(store: Store, registry: AgentRegistry):
    _scheduler(store, registry).validate([node("a"), node("b"), node("c")])


# -- refusals ----------------------------------------------------------------


def test_refuses_duplicate_node_ids(store: Store, registry: AgentRegistry):
    scheduler = _scheduler(store, registry)
    with pytest.raises(ValueError, match="duplicate node ids"):
        scheduler.validate([node("a"), node("a")])


def test_refuses_a_dependency_on_an_unknown_node(store: Store, registry: AgentRegistry):
    scheduler = _scheduler(store, registry)
    with pytest.raises(ValueError, match="depends on unknown node missing"):
        scheduler.validate([node("a", depends_on=["missing"])])


def test_refuses_a_direct_cycle(store: Store, registry: AgentRegistry):
    scheduler = _scheduler(store, registry)
    with pytest.raises(ValueError, match="cycle detected"):
        scheduler.validate([node("a", depends_on=["b"]), node("b", depends_on=["a"])])


def test_refuses_a_self_cycle(store: Store, registry: AgentRegistry):
    scheduler = _scheduler(store, registry)
    with pytest.raises(ValueError, match="cycle detected"):
        scheduler.validate([node("a", depends_on=["a"])])


def test_refuses_a_long_cycle_not_reachable_from_the_first_node(store: Store, registry: AgentRegistry):
    """The cycle sits in a component the outer loop reaches last; the DFS must still find it."""
    scheduler = _scheduler(store, registry)
    plan = [
        node("root"),
        node("x", depends_on=["y"]),
        node("y", depends_on=["z"]),
        node("z", depends_on=["x"]),
    ]
    with pytest.raises(ValueError, match="cycle detected"):
        scheduler.validate(plan)


def test_refuses_an_unregistered_agent(store: Store, registry: AgentRegistry):
    scheduler = _scheduler(store, registry)
    with pytest.raises(Exception, match="ghost-agent"):
        scheduler.validate([node("a", agent="ghost-agent")])


# -- registry contract -------------------------------------------------------


def test_registry_require_is_what_the_validator_uses(store: Store, registry: AgentRegistry):
    """The rule is delegated, so replacing the registry changes what is accepted."""
    scheduler = _scheduler(store, registry)
    scheduler.validate([node("a", agent="literature-agent")])  # accepted

    class Empty:
        def require(self, name: str) -> Any:
            raise KeyError(name)

    with pytest.raises(KeyError):
        DagScheduler(store, agent_runner=None, registry=Empty()).validate([node("a")])
