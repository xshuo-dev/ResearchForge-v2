"""P0 cost protection: request-level audit recording.

Every model call is recorded as one immutable row so a cost can be traced to the
agent, the task and the DAG node that produced it. No credential of any kind is
ever part of a record: only the provider name and the model.
"""

from __future__ import annotations

import uuid
from typing import Any

#: Mirrors ``llm_call_log.http_status``. The adapter sits above the transport, so
#: a successful call is recorded as the literal ``"200"``; a failed one records
#: the exception type, which is the honest value available at this layer.
SUCCESS_STATUS = "200"


def new_trace_id() -> str:
    return uuid.uuid4().hex


class RequestAuditor:
    """Writes one ``llm_call_log`` row per model request."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def record(
        self,
        *,
        task_id: str | None = None,
        dag_id: str | None = None,
        agent_name: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        request_id: str | None = None,
        trace_id: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        estimated_cost: float | None = None,
        actual_cost: float | None = None,
        latency_ms: int | None = None,
        http_status: str | None = SUCCESS_STATUS,
        retry_count: int = 0,
        status: str = "ok",
        reason: str | None = None,
        created_at: str | None = None,
    ) -> int:
        return self.store.record_llm_call(
            {
                "request_id": request_id or uuid.uuid4().hex,
                "trace_id": trace_id or new_trace_id(),
                "dag_id": dag_id,
                "task_id": task_id,
                "agent_name": agent_name,
                "provider": provider,
                "model": model,
                "created_at": created_at,
                "input_tokens": int(input_tokens or 0),
                "output_tokens": int(output_tokens or 0),
                "cached_tokens": int(cached_tokens or 0),
                # ``None`` means "not known" and is stored as NULL. A missing price
                # must never be recorded as a cost of zero.
                "estimated_cost": estimated_cost,
                "actual_cost": actual_cost,
                "latency_ms": latency_ms,
                "http_status": http_status,
                "retry_count": int(retry_count or 0),
                "status": status,
                "reason": reason,
            }
        )

    def record_refusal(
        self,
        *,
        task_id: str | None = None,
        dag_id: str | None = None,
        agent_name: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        request_id: str,
        trace_id: str,
        reason: str,
        retry_count: int = 0,
        latency_ms: int = 0,
    ) -> int:
        """Record a request the guard refused before it reached the model."""
        return self.record(
            task_id=task_id, dag_id=dag_id, agent_name=agent_name, provider=provider,
            model=model, request_id=request_id, trace_id=trace_id,
            http_status="none", status="rejected", reason=reason,
            retry_count=retry_count, latency_ms=latency_ms,
        )


__all__ = ["RequestAuditor", "SUCCESS_STATUS", "new_trace_id"]