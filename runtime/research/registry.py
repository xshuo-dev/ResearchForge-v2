"""P4.1: a unified Research Capability Registry.

Every research capability the product offers is registered here with a single,
auditable description: identity, input/output schema, provider, execution mode,
timeout, retry policy, permission, cost policy and validation rules. Business
code and the UI reach capabilities through this registry instead of importing
each provider or service directly, so the research domain stays owned by
ResearchForge rather than scattered across external harnesses.

The registry is deliberately thin: it describes capabilities and dispatches to
the real, already-built executors (literature adapters, PDF parsing, evidence
extraction, claim/citation verification, the research workflow). It never
re-implements those executors.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


def _to_snake(name: str) -> str:
    """``projectId`` -> ``project_id``.

    Capability schemas are declared in the camelCase the product API speaks; executors are
    written against Python's snake_case. The conversion happens once, at the dispatch
    boundary, so declarations and callers stay consistent.
    """

    out: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            out.append("_")
        out.append(char.lower())
    return "".join(out)


def _snake_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {_to_snake(key): value for key, value in kwargs.items()}


class CapabilityError(ValueError):
    """A capability is unknown, mis-declared, or its execution failed."""


class ExecutionError(CapabilityError):
    """A capability was found but its execution raised."""


@dataclass(frozen=True)
class Capability:
    """The full, auditable description of one research capability."""

    capability_id: str
    capability_name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    provider: str
    execution_mode: str  # "deterministic" | "model" | "network"
    timeout: float
    retry_policy: dict[str, Any]
    permission: str
    cost_policy: dict[str, Any]
    validation_rules: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "capabilityId": self.capability_id,
            "capabilityName": self.capability_name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "outputSchema": self.output_schema,
            "provider": self.provider,
            "execution_mode": self.execution_mode,
            "timeout": self.timeout,
            "retry_policy": self.retry_policy,
            "permission": self.permission,
            "cost_policy": self.cost_policy,
            "validationRules": list(self.validation_rules),
        }


@dataclass
class _Registration:
    capability: Capability
    executor: Callable[..., Any] | None


def _schema(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props}


class CapabilityRegistry:
    """Register, describe, validate and execute research capabilities."""

    def __init__(self) -> None:
        self._caps: dict[str, _Registration] = {}

    # ------------------------------------------------------------------ register
    def register(
        self,
        capability: Capability,
        executor: Callable[..., Any] | None = None,
        *,
        replace: bool = False,
    ) -> Capability:
        if not capability.capability_id:
            raise CapabilityError("capability_id is required")
        if capability.capability_id in self._caps and not replace:
            raise CapabilityError(f"capability {capability.capability_id!r} already registered")
        self._caps[capability.capability_id] = _Registration(capability, executor)
        return capability

    # ------------------------------------------------------------------ describe
    def get(self, capability_id: str) -> Capability:
        reg = self._caps.get(capability_id)
        if reg is None:
            raise CapabilityError(f"unknown capability {capability_id!r}")
        return reg.capability

    def list(self) -> list[Capability]:
        return [reg.capability for reg in sorted(self._caps.values(), key=lambda r: r.capability.capability_id)]

    def describe(self) -> dict[str, Any]:
        return {
            "capabilities": [c.to_dict() for c in self.list()],
            "count": len(self._caps),
        }

    def has(self, capability_id: str) -> bool:
        return capability_id in self._caps

    # ------------------------------------------------------------------ execute
    def execute(self, capability_id: str, *args: Any, **kwargs: Any) -> Any:
        """Validate the call then run the registered executor under a timeout."""
        reg = self._caps.get(capability_id)
        if reg is None:
            raise CapabilityError(f"unknown capability {capability_id!r}")
        cap = reg.capability
        if reg.executor is None:
            raise CapabilityError(f"capability {capability_id!r} is declared but has no executor")
        self._validate(cap, kwargs)
        return self._run(cap.capability_id, reg.executor, cap.timeout, args, _snake_kwargs(kwargs))

    def _validate(self, cap: Capability, kwargs: dict[str, Any]) -> None:
        required = (cap.input_schema or {}).get("required", [])
        for key in required:
            if key not in kwargs or kwargs[key] in (None, ""):
                raise CapabilityError(f"capability {cap.capability_id!r} requires {key!r}")
        for rule in cap.validation_rules:
            if not self._check(rule, kwargs):
                raise CapabilityError(
                    f"capability {cap.capability_id!r} validation failed: {rule}"
                )

    def _check(self, rule: str, kwargs: dict[str, Any]) -> bool:
        # Rules are simple, declarative predicates over the call arguments.
        if rule.startswith("require:"):
            key = rule.split(":", 1)[1].strip()
            return bool(kwargs.get(key))
        if rule.startswith("limit:"):
            key, _, maxv = rule.partition(":")
            # limit:<name>=<n>
            if "=" in maxv:
                name, _, bound = maxv.rpartition("=")
                val = kwargs.get(name.strip(), 0)
                try:
                    return int(val) <= int(bound)
                except (TypeError, ValueError):
                    return False
            return True
        if rule.startswith("nonempty:"):
            key = rule.split(":", 1)[1].strip()
            return bool(kwargs.get(key))
        return True

    def _run(self, capability_id: str, executor: Callable[..., Any], timeout: float, args: tuple, kwargs: dict) -> Any:
        """Run one capability under a soft wall-clock bound.

        The timeout here is a *soft* bound: when ``thread.join(timeout)`` returns
        with the worker still alive we raise :class:`ExecutionError` so the
        caller never waits past the budget, but the orphaned thread keeps
        executing (Python threads cannot be killed). That is acceptable
        because every production executor is subprocess-backed and enforces
        its own hard timeout on the child, so an orphaned capability thread
        cannot outlive its real work; the thread simply drains afterwards.
        """
        if not timeout or timeout <= 0:
            return executor(*args, **kwargs)
        # The registry enforces a wall-clock bound; executors that need a hard
        # kill of a subprocess use the harness watchdog, this is the soft bound.
        import threading

        result: dict[str, Any] = {}

        def target() -> None:
            try:
                result["value"] = executor(*args, **kwargs)
            except BaseException as exc:  # noqa: BLE001
                result["error"] = exc

        thread = threading.Thread(target=target, name=f"capability-{capability_id}", daemon=True)
        thread.start()
        thread.join(timeout=timeout)
        if thread.is_alive():
            raise ExecutionError(f"capability {capability_id!r} execution exceeded {timeout}s")
        if "error" in result:
            # A refusal raised inside the executor (validation, a missing project, a refused
            # document) is already accurate; re-wrapping it would hide the real reason.
            if isinstance(result["error"], CapabilityError):
                raise result["error"]
            raise ExecutionError(
                f"capability {capability_id!r} execution failed: "
                f"{type(result['error']).__name__}: {result['error']}"
            ) from result["error"]
        return result.get("value")


__all__ = [
    "Capability",
    "CapabilityError",
    "CapabilityRegistry",
    "ExecutionError",
]
