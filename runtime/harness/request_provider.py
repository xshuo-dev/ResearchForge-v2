"""Request-scoped provider override (RC-P2).

``start(..., provider_override=...)`` lets one conversation or one DAG node use
a different provider/model for that single run without touching the stored
global configuration — concurrent agents on different providers no longer
clobber each other.
"""

from __future__ import annotations

from typing import Any

from runtime.llm_provider import ProviderConfig


def resolve_request_provider(
    base_factory: Any,
    override: dict[str, Any] | None,
) -> Any:
    """Return a provider for this request.

    ``override`` may carry ``provider``, ``baseUrl``, ``model`` and ``apiKey``.
    Any field that is absent or blank falls back to the stored configuration, so
    a caller can override just the model while keeping the global key.
    A blank/None override returns the global provider untouched.
    """
    config = base_factory()
    if not isinstance(override, dict) or not override:
        return config

    name = str(override.get("provider") or "").strip()
    base_url = str(override.get("baseUrl") or "").strip()
    model = str(override.get("model") or "").strip()
    api_key = str(override.get("apiKey") or "").strip()
    key_env = str(override.get("keyEnv") or "").strip()

    if not any((name, base_url, model, api_key, key_env)):
        return config

    from runtime.llm_provider import litellm_model

    return ProviderConfig(
        name=name or config.name,
        base_url=(base_url or config.base_url).rstrip("/"),
        model=model or config.model,
        key_env=key_env or config.key_env,
        api_key=api_key or config.api_key,
        key_source="request override" if (api_key or name or model or base_url) else config.key_source,
    )
