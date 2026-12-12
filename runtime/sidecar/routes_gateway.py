"""OpenAI-compatible gateway endpoint for ResearchForge's account pool.

External agents (Claude Code, Codex, Cursor, ...) point their OpenAI-compatible
base URL at this endpoint. Requests are fanned out through the pooled accounts
with automatic rate-limit failover — the core Magpie capability.

Routes:
  GET  /v1/gateway/models          -> OpenAI-style model list from all providers
  POST /v1/gateway/chat/completions -> chat completion with pool failover
  GET  /v1/gateway/status          -> pool health (no secrets)
"""
from __future__ import annotations

import json
import time
from http import HTTPStatus
from typing import Any

from runtime import llm_registry as reg
from runtime.llm_pool import PooledCompletion


def _error(message: str, status: int = 400):
    return status, {"error": {"message": message, "type": "gateway_error"}}


def handle(server: Any, method: str, parts: list[str], query: dict, body: bytes):
    store, secrets = server.store, server.secrets
    tail = parts[2:]  # gateway/...

    # GET /gateway/status
    if tail == ["status"] and method == "GET":
        providers = reg.providers(store, secrets)
        accounts = reg.accounts(store, secrets)
        ap, aa = reg.active_ids(store)
        return HTTPStatus.OK, {
            "providers": len(providers),
            "accounts": len(accounts),
            "activeProviderId": ap,
            "activeAccountId": aa,
            "status": "ok" if providers and accounts else "unconfigured",
        }

    # GET /gateway/models -> union of all selected models, OpenAI-style
    if tail == ["models"] and method == "GET":
        models: list[dict[str, Any]] = []
        seen: set[str] = set()
        for provider in reg.providers(store, secrets):
            for m in provider.get("selectedModels") or provider.get("models") or []:
                if m in seen:
                    continue
                seen.add(m)
                models.append({
                    "id": m,
                    "object": "model",
                    "owned_by": provider.get("name", "researchforge"),
                    "created": int(time.time()),
                })
        return HTTPStatus.OK, {"object": "list", "data": models}

    # POST /gateway/chat/completions -> pooled completion
    if tail == ["chat", "completions"] and method == "POST":
        try:
            payload = server._json(body)
        except (ValueError, TypeError):
            return _error("invalid JSON body")
        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            return _error("messages must be a non-empty array")
        model = str(payload.get("model") or "").strip()

        # Resolve which provider owns the requested model; defaults to active.
        providers = reg.providers(store, secrets)
        ap, _ = reg.active_ids(store)
        provider = next((p for p in providers if p.get("id") == ap), providers[0] if providers else None)
        if model:
            provider = next(
                (p for p in providers if model in (p.get("selectedModels") or p.get("models") or [])),
                provider,
            )
        if not provider:
            return _error("no provider configured", 503)

        # Build a ProviderConfig for the pool wrapper.
        from runtime.llm_provider import ProviderConfig
        config = ProviderConfig(
            name=provider.get("name", "pool"),
            base_url=str(provider.get("baseUrl", "")).rstrip("/"),
            model=model or (provider.get("selectedModels") or provider.get("models") or [""])[0],
            key_env="pool",
            api_key="",  # the pool supplies the real key per account
            key_source="gateway pool",
        )

        # Pass through common OpenAI args the pool should forward to litellm.
        passthrough = {
            k: v for k, v in payload.items()
            if k in ("temperature", "top_p", "max_tokens", "stream", "stop", "n", "presence_penalty", "frequency_penalty")
        }
        pool = PooledCompletion(store, secrets, cooldown=server.gateway_cooldown if hasattr(server, "gateway_cooldown") else None)
        try:
            response = pool(config, messages, **passthrough)
        except Exception as error:  # gateway must surface errors in OpenAI shape
            return _error(f"{type(error).__name__}: {error}", 502)

        # litellm response is already OpenAI-shaped; return it as-is.
        if hasattr(response, "model_dump"):
            return HTTPStatus.OK, response.model_dump()
        if isinstance(response, dict):
            return HTTPStatus.OK, response
        return HTTPStatus.OK, json.loads(json.dumps(response, default=str))

    return HTTPStatus.NOT_FOUND, {"error": {"message": "unknown gateway route", "type": "invalid_request_error"}}
