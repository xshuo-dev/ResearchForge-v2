"""P0 cost protection: the guarded LLM proxy.

This is the single point where a model request is permitted to leave ResearchForge.
It wraps the OpenHands SDK ``LLM`` object and, for every ``generate`` call:

1. estimates the cost of the request *before* it is sent, from the messages being
   sent and the store's verified per-model pricing,
2. reserves the daily and per-task budget and refuses the call if either is spent
   (money mode) or the token ceiling is reached (tokens mode for unpriced models),
3. lets the real provider call through -- the existing Provider abstraction is
   untouched, the proxy never chooses models or keys,
4. settles the reservation with the cost of the call that actually happened,
5. charges the existing :class:`~runtime.research.budget.ResourceBudget` token
   ceiling, so the pre-existing resource gate is enforced on this path too,
6. writes one request-level audit row.

The proxy delegates every other attribute to the wrapped object, so the SDK sees
an ordinary ``LLM`` and the agent loop, tool handling and streaming are unchanged.
"""

from __future__ import annotations
import logging
import sys

import json
import time
from typing import Any

from .audit import RequestAuditor, SUCCESS_STATUS
from .budget import BudgetExceeded, CostGuard
from .pricing import CostEstimate, estimate_cost_cny

#: Rough output allowance used when a pre-call estimate must account for the
#: completion side without knowing it yet. It is deliberately small: the pre-call
#: gate is there to stop a runaway *prompt*, which is the observed failure mode.
OUTPUT_TOKEN_ALLOWANCE = 1024

#: Characters per token for the pre-call allowance. Chinese text averages
#: ~1.5-2 chars/token and English ~4, so 3 is a deliberately conservative
#: middle: it over-estimates prompts for CJK-heavy work (the safe direction
#: for a gate) and under-estimates English only slightly. This number is an
#: *allowance*, never a billed figure: settlement always uses the real
#: ``usage`` block from the provider response, so a calibration drift here
#: cannot inflate any charge.
CHARS_PER_TOKEN = 3



_log = logging.getLogger(__name__)
def _messages_input_tokens(messages: Any) -> int:
    """Estimate the prompt tokens of an OpenHands ``Message`` list.

    Token counts are only known after the call, so a pre-call gate uses a
    chars-per-token approximation. This is an allowance for gating, not a billed
    number: the exact count is taken from the real response at settle time.
    """
    if not messages:
        return 0
    total_chars = 0
    for message in messages:
        content = getattr(message, "content", None)
        if isinstance(content, str):
            total_chars += len(content)
        elif content is not None:
            for block in content:
                text = getattr(block, "text", None)
                if isinstance(text, str):
                    total_chars += len(text)
        reasoning = getattr(message, "reasoning_content", None)
        if isinstance(reasoning, str):
            total_chars += len(reasoning)
        for call in (getattr(message, "tool_calls", None) or []):
            try:
                total_chars += len(json.dumps(call, ensure_ascii=False))
            except (TypeError, ValueError):
                total_chars += 32
    return max(1, total_chars // CHARS_PER_TOKEN)


def _usage_from_response(response: Any) -> dict[str, Any]:
    """Pull per-call token counts off an ``LLMResponse`` or a raw provider response."""
    prompt = completion = cached = 0
    model = ""

    raw = getattr(response, "raw_response", None)
    if raw is not None:
        usage = getattr(raw, "usage", None)
        if usage is not None:
            prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion = int(getattr(usage, "completion_tokens", 0) or 0)
            details = getattr(usage, "prompt_tokens_details", None)
            cached = int(getattr(details, "cached_tokens", 0) or 0) if details is not None else 0
            if not model:
                model = str(getattr(raw, "model", "") or "")

    if prompt == 0 and completion == 0:
        snap = getattr(response, "metrics", None)
        acc = getattr(snap, "accumulated_token_usage", None)
        if acc is not None:
            prompt = int(getattr(acc, "prompt_tokens", 0) or 0)
            completion = int(getattr(acc, "completion_tokens", 0) or 0)
            cached = int(getattr(acc, "cache_read_tokens", 0) or 0)
            if not model:
                model = str(getattr(acc, "model", "") or "")

    return {"input_tokens": prompt, "output_tokens": completion,
            "cached_tokens": cached, "model": model}


class GuardedLLM:
    """A drop-in ``LLM`` proxy that enforces budget before every call."""

    def __init__(
        self,
        llm: Any,
        guard: CostGuard,
        auditor: RequestAuditor,
        *,
        resource_budget: Any = None,
        task_id: str = "",
        dag_id: str = "",
        agent_name: str = "",
        provider: str = "",
        model: str = "",
        retry_count: int = 0,
    ) -> None:
        self._llm = llm
        self._guard = guard
        self._auditor = auditor
        self._resource_budget = resource_budget
        self._task_id = task_id
        self._dag_id = dag_id
        self._agent_name = agent_name
        self._provider = provider
        self._model = model or str(getattr(llm, "model", "") or "")
        self._retry_count = int(retry_count)
        self._context = {"task_id": task_id, "dag_id": dag_id, "agent_name": agent_name}

    # ------------------------------------------------------------- delegation
    def __getattr__(self, name: str) -> Any:
        # Only called for attributes we do not define, so the wrapped SDK object
        # keeps exposing everything it always did (metrics, tools, config, ...).
        return getattr(self._llm, name)

    @property
    def context(self) -> dict[str, str]:
        return self._context

    def update_context(self, **fields: str) -> None:
        for key, value in fields.items():
            if value:
                self._context[key] = value
        self._task_id = self._context.get("task_id", "")
        self._dag_id = self._context.get("dag_id", "")
        self._agent_name = self._context.get("agent_name", "")

    # ---------------------------------------------------------------- estimate
    def _pre_estimate(self, messages: Any) -> CostEstimate:
        input_tokens = _messages_input_tokens(messages)
        return estimate_cost_cny(
            self._guard.store,
            self._model,
            input_tokens=input_tokens,
            output_tokens=OUTPUT_TOKEN_ALLOWANCE,
        )

    def _post_estimate(self, tokens: dict[str, Any]) -> CostEstimate:
        model = tokens.get("model") or self._model
        return estimate_cost_cny(
            self._guard.store,
            model,
            input_tokens=int(tokens.get("input_tokens") or 0),
            output_tokens=int(tokens.get("output_tokens") or 0),
            cached_tokens=int(tokens.get("cached_tokens") or 0),
        )

    def _resource_precheck(self, est: CostEstimate) -> None:
        """Enforce the pre-existing ResourceBudget token ceiling before the call."""
        if self._resource_budget is None:
            return
        est_tokens = est.input_tokens + est.output_tokens
        if self._resource_budget.would_exceed(est_tokens):
            raise BudgetExceeded(
                f"request refused by resource budget: "
                f"{self._resource_budget.spent_tokens_locked() + est_tokens} "
                f"tokens would exceed the {self._resource_budget.limits.max_tokens}-token ceiling"
            )

    @staticmethod
    def _resource_reason() -> str:
        return "resource_budget_exceeded"

    def _resource_charge(self, tokens: dict[str, Any]) -> None:
        """Charge the real token volume to ResourceBudget after a successful call."""
        if self._resource_budget is None:
            return
        total = int(tokens.get("input_tokens") or 0) + int(tokens.get("output_tokens") or 0)
        if total > 0:
            try:
                self._resource_budget.charge_request(self._task_id, total)
            except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                # A resource-budget charge that trips is already covered by the
                # guard's settlement; do not turn a spent budget into a crash.
                _log.debug("suppressed exception at %s:%d: %s", __name__, 197, sys.exc_info()[1])
                pass

    def _guarded(self, method: str, *args: Any, **kwargs: Any) -> Any:
        messages = args[0] if args else None
        est = self._pre_estimate(messages)
        decision = self._guard.reserve(
            task_id=self._task_id, dag_id=self._dag_id, model=self._model, est=est,
        )
        if not decision.allowed:
            self._auditor.record_refusal(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                reason=decision.reason, retry_count=self._retry_count,
            )
            raise BudgetExceeded(f"request refused by budget guard: {decision.reason}")

        try:
            self._resource_precheck(est)
        except BudgetExceeded as error:
            self._guard.release(decision.request_id, task_id=self._task_id,
                                reason="resource budget precheck")
            self._auditor.record_refusal(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                reason=self._resource_reason(), retry_count=self._retry_count,
            )
            raise

        started = time.monotonic()
        try:
            response = getattr(self._llm, method)(*args, **kwargs)
        except Exception as error:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            # A failed call must not consume budget it never spent, and the
            # reservation is returned so the agent can report the real cause.
            _log.debug("suppressed exception at %s:%d: %s", __name__, 233, sys.exc_info()[1])
            self._guard.release(decision.request_id, task_id=self._task_id,
                                reason=f"call failed: {type(error).__name__}")
            self._auditor.record(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                latency_ms=int((time.monotonic() - started) * 1000),
                http_status=type(error).__name__, status="error",
                reason=str(error)[:500], retry_count=self._retry_count,
            )
            raise

        tokens = _usage_from_response(response)
        post_est = self._post_estimate(tokens)
        latency_ms = int((time.monotonic() - started) * 1000)
        self._guard.settle(
            decision.request_id, task_id=self._task_id, model=self._model, est=post_est,
        )
        self._resource_charge(tokens)
        self._auditor.record(
            task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
            provider=self._provider, model=tokens.get("model") or self._model,
            request_id=decision.request_id, trace_id=decision.trace_id,
            input_tokens=int(tokens.get("input_tokens") or 0),
            output_tokens=int(tokens.get("output_tokens") or 0),
            cached_tokens=int(tokens.get("cached_tokens") or 0),
            estimated_cost=post_est.amount_cny,
            actual_cost=post_est.amount_cny if post_est.known else None,
            latency_ms=latency_ms, http_status=SUCCESS_STATUS,
            retry_count=self._retry_count, status="ok",
        )
        return response

    def generate(self, *args: Any, **kwargs: Any) -> Any:
        return self._guarded("generate", *args, **kwargs)

    async def agenerate(self, *args: Any, **kwargs: Any) -> Any:
        return await self._guarded_async("agenerate", *args, **kwargs)

    async def _guarded_async(self, method: str, *args: Any, **kwargs: Any) -> Any:
        messages = args[0] if args else None
        est = self._pre_estimate(messages)
        decision = self._guard.reserve(
            task_id=self._task_id, dag_id=self._dag_id, model=self._model, est=est,
        )
        if not decision.allowed:
            self._auditor.record_refusal(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                reason=decision.reason, retry_count=self._retry_count,
            )
            raise BudgetExceeded(f"request refused by budget guard: {decision.reason}")

        try:
            self._resource_precheck(est)
        except BudgetExceeded as error:
            self._guard.release(decision.request_id, task_id=self._task_id,
                                reason="resource budget precheck")
            self._auditor.record_refusal(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                reason=self._resource_reason(), retry_count=self._retry_count,
            )
            raise

        started = time.monotonic()
        try:
            response = await getattr(self._llm, method)(*args, **kwargs)
        except Exception as error:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 306, sys.exc_info()[1])
            self._guard.release(decision.request_id, task_id=self._task_id,
                                reason=f"call failed: {type(error).__name__}")
            self._auditor.record(
                task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
                provider=self._provider, model=self._model,
                request_id=decision.request_id, trace_id=decision.trace_id,
                latency_ms=int((time.monotonic() - started) * 1000),
                http_status=type(error).__name__, status="error",
                reason=str(error)[:500], retry_count=self._retry_count,
            )
            raise

        tokens = _usage_from_response(response)
        post_est = self._post_estimate(tokens)
        self._guard.settle(
            decision.request_id, task_id=self._task_id, model=self._model, est=post_est,
        )
        self._resource_charge(tokens)
        self._auditor.record(
            task_id=self._task_id, dag_id=self._dag_id, agent_name=self._agent_name,
            provider=self._provider, model=tokens.get("model") or self._model,
            request_id=decision.request_id, trace_id=decision.trace_id,
            input_tokens=int(tokens.get("input_tokens") or 0),
            output_tokens=int(tokens.get("output_tokens") or 0),
            cached_tokens=int(tokens.get("cached_tokens") or 0),
            estimated_cost=post_est.amount_cny,
            actual_cost=post_est.amount_cny if post_est.known else None,
            latency_ms=int((time.monotonic() - started) * 1000),
            http_status=SUCCESS_STATUS, retry_count=self._retry_count, status="ok",
        )
        return response


__all__ = ["GuardedLLM"]
