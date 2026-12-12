"""Token-level streaming for the orchestrator (RC-P1).

``plan_stream`` mirrors :meth:`HarnessOrchestrator.plan` but consumes the model
reply incrementally through litellm's streaming iterator and invokes ``on_token``
for every non-empty delta. The parsed plan is identical to the non-streaming
path — streaming changes the transport, never the contract.
"""

from __future__ import annotations
import logging
import sys

import json
import time
from typing import Any, Callable

from runtime.harness.orchestrator import ORCHESTRATOR_SYSTEM_PROMPT, OrchestratorError
from runtime.llm_provider import ProviderConfig, ProviderError, litellm_model



_log = logging.getLogger(__name__)
def plan_stream(
    orchestrator,
    goal: str,
    *,
    on_token: Callable[[str], None],
    max_tokens: int = 2048,
) -> Any:
    """Stream a plan token-by-token; returns the same ProjectPlan as ``plan``.

    ``on_token`` fires with each text delta as it arrives. Failures still raise
    :class:`OrchestratorError` with the real cause — a dropped stream is an
    error, never silently replaced with a cached answer.
    """
    if not str(goal or "").strip():
        raise OrchestratorError("the research goal must not be empty")
    try:
        config: ProviderConfig = orchestrator._provider_factory()
        config.require_key()
    except ProviderError as error:
        raise OrchestratorError(str(error)) from error

    messages = [
        {"role": "system", "content": ORCHESTRATOR_SYSTEM_PROMPT},
        {"role": "user", "content": goal},
    ]

    started = time.time()
    chunks: list[str] = []
    try:
        stream = orchestrator._complete(
            config,
            messages,
            max_tokens=max_tokens,
            stream=True,
        )
        for event in stream:
            delta = getattr(event.choices[0], "delta", None)
            text = getattr(delta, "content", None) if delta is not None else None
            if not text:
                continue
            chunks.append(str(text))
            try:
                on_token(str(text))
            except Exception:  # noqa: BLE001 - a slow UI must never abort the model call
                _log.debug("suppressed exception at %s:%d: %s", __name__, 62, sys.exc_info()[1])
                pass
    except OrchestratorError:
        raise
    except Exception as error:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 66, sys.exc_info()[1])
        raise OrchestratorError(f"the model call failed: {type(error).__name__}: {error}") from error

    text = "".join(chunks).strip()
    if not text:
        raise OrchestratorError("the model returned an empty completion")

    parsed = orchestrator._parse_json(text)
    if not isinstance(parsed, dict):
        raise OrchestratorError("the model returned a plan that is not a JSON object")
    return orchestrator._build_plan_from_json(parsed)
