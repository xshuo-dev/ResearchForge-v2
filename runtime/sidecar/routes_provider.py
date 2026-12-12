"""Moved out of server.py; `server` is the Sidecar instance."""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: Any, parts: Any, query: Any, body: Any):
    """Body of Sidecar._provider."""
    """Safe LLM provider configuration: masked status, DPAPI-protected key store."""

    # Multi-provider registry routes (/v1/providers/*) — Magpie-style pooling.
    if len(parts) >= 2 and parts[1] == "providers":
        from .routes_llm_registry import handle as _registry_handle
        return _registry_handle(server, method, parts, query, body)

    # OpenAI-compatible gateway for external agents (/v1/gateway/*).
    if len(parts) >= 2 and parts[1] == "gateway":
        from .routes_gateway import handle as _gateway_handle
        return _gateway_handle(server, method, parts, query, body)

    from runtime.llm_provider import ProviderError, litellm_model

    if parts[1:] == ["provider"] and method == "GET":
        return HTTPStatus.OK, server._provider_payload()

    if parts[1:] == ["provider"] and method == "POST":
        payload = server._json(body)
        provider = str(payload.get("provider") or "").strip().lower()
        base_url = str(payload.get("baseUrl") or payload.get("base_url") or "").strip()
        model = str(payload.get("model") or "").strip()
        key_env = str(payload.get("keyEnv") or payload.get("key_env") or "").strip()
        api_key = str(payload.get("apiKey") or payload.get("api_key") or "").strip()

        allowed = {"deepseek", "openai", "openai-compatible", "qwen", "glm", "anthropic", "gemini"}
        canonical = provider if provider in allowed else "deepseek"
        if provider and provider not in allowed:
            return HTTPStatus.BAD_REQUEST, {"error": f"unsupported provider: {provider}"}

        server.store.set_setting("llm.provider", canonical)
        if base_url:
            server.store.set_setting("llm.base_url", base_url.rstrip("/"))
        if model:
            server.store.set_setting("llm.model", model)
        if key_env:
            server.store.set_setting("llm.key_env", key_env)
        if api_key:
            try:
                server.secrets.put("llm", "api_key", api_key)
            except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
                return HTTPStatus.BAD_REQUEST, {"error": f"could not store key: {error}"}
            # Recorded here, not in the UI, so the age of a key is a fact the
            # backend owns: rotation reminders cannot drift from what was stored.
            server.store.set_setting("llm.key_rotated_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))

        server.store.audit(
            "provider_configured",
            {"provider": canonical, "baseUrl": base_url, "model": model, "keyStored": bool(api_key)},
        )
        return HTTPStatus.OK, server._provider_payload()

    if parts[1:] == ["provider", "import-env"] and method == "POST":
        """Copy an operator's RF_LLM_* environment block into the stored config.

        The key is moved into the DPAPI-protected store and is never echoed
        back; the response only carries the masked describe() payload plus
        which fields were imported. Nothing is invented: if the environment
        carries neither RF_LLM_* nor a key, the route refuses.
        """
        import os as _os

        from runtime.llm_provider import DEEPSEEK_KEY_ENV

        env_provider = _os.environ.get("RF_LLM_PROVIDER", "").strip()
        env_base = _os.environ.get("RF_LLM_BASE_URL", "").strip()
        env_model = _os.environ.get("RF_LLM_MODEL", "").strip()
        env_key_env = _os.environ.get("RF_LLM_KEY_ENV", "").strip()
        key_env = env_key_env or DEEPSEEK_KEY_ENV
        env_key = _os.environ.get(key_env, "").strip()

        if not any((env_provider, env_base, env_model, env_key_env, env_key)):
            return HTTPStatus.BAD_REQUEST, {
                "error": (
                    "no RF_LLM_PROVIDER / RF_LLM_BASE_URL / RF_LLM_MODEL / RF_LLM_KEY_ENV "
                    f"or {DEEPSEEK_KEY_ENV} found in the sidecar environment"
                )
            }

        imported: dict[str, Any] = {}
        if env_provider:
            server.store.set_setting("llm.provider", env_provider.lower())
            imported["provider"] = env_provider.lower()
        if env_base:
            server.store.set_setting("llm.base_url", env_base.rstrip("/"))
            imported["baseUrl"] = env_base.rstrip("/")
        if env_model:
            server.store.set_setting("llm.model", env_model)
            imported["model"] = env_model
        if env_key_env:
            server.store.set_setting("llm.key_env", env_key_env)
            imported["keyEnv"] = env_key_env
        if env_key:
            try:
                server.secrets.put("llm", "api_key", env_key)
            except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
                return HTTPStatus.BAD_REQUEST, {"error": f"could not store key: {error}"}
            imported["keyStored"] = True
            server.store.set_setting("llm.key_rotated_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))

        server.store.audit(
            "provider_imported_from_env",
            {"fields": sorted(imported.keys()), "keyEnv": key_env},
        )
        return HTTPStatus.OK, {
            "provider": server._provider_payload()["provider"],
            "imported": imported,
        }

    if parts[1:] == ["provider", "test"] and method == "POST":
        import litellm

        config = server._provider_factory()
        try:
            api_key = config.require_key()
        except ProviderError as error:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error), "provider": config.describe()}
        try:
            started = time.time()
            response = litellm.completion(
                model=litellm_model(config),
                messages=[{"role": "user", "content": "Reply with exactly: ok"}],
                api_key=api_key,
                api_base=config.base_url,
                max_tokens=16,
            )
            elapsed = round(time.time() - started, 3)
            content = ""
            try:
                content = str(response.choices[0].message.content or "")
            except (AttributeError, IndexError, TypeError):
                content = ""
            return HTTPStatus.OK, {
                "ok": True,
                "elapsedSeconds": elapsed,
                "reply": content[:64],
                "provider": config.describe(),
            }
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.OK, {
                "ok": False,
                "error": f"{type(error).__name__}: {error}",
                "provider": config.describe(),
            }

    # --- Multi-model management (Magpie-style) ---------------------------------
    if parts[1:] == ["provider", "models"] and method == "GET":
        return HTTPStatus.OK, {"models": server._provider_models(), "active": str(server.store.get_setting("llm.model", "") or "")}

    if parts[1:] == ["provider", "models"] and method == "POST":
        """Add a model id to the configured list. Body: {model: string, activate?: bool}."""
        import json as _json

        payload = server._json(body)
        model = str(payload.get("model") or "").strip()
        if not model:
            return HTTPStatus.BAD_REQUEST, {"error": "model id is required"}
        activate = bool(payload.get("activate"))
        models = server._provider_models()
        if model not in models:
            models.append(model)
        server.store.set_setting("llm.models", _json.dumps(models, ensure_ascii=False))
        if activate or not str(server.store.get_setting("llm.model", "") or "").strip():
            server.store.set_setting("llm.model", model)
        server.store.audit("provider_model_added", {"model": model, "activate": activate})
        return HTTPStatus.OK, {"provider": server._provider_payload()["provider"]}

    if len(parts) == 4 and parts[1:3] == ["provider", "models"] and method == "DELETE":
        """Remove a model id. The active model cannot be removed until another is active."""
        import json as _json

        model = parts[3]
        models = server._provider_models()
        active = str(server.store.get_setting("llm.model", "") or "").strip()
        if model not in models:
            return HTTPStatus.NOT_FOUND, {"error": f"model {model!r} is not configured"}
        if model == active:
            return HTTPStatus.BAD_REQUEST, {"error": "activate another model before deleting the active one"}
        models = [m for m in models if m != model]
        server.store.set_setting("llm.models", _json.dumps(models, ensure_ascii=False))
        server.store.audit("provider_model_removed", {"model": model})
        return HTTPStatus.OK, {"provider": server._provider_payload()["provider"]}

    if parts[1:] == ["provider", "model", "activate"] and method == "POST":
        """Switch the active model. Body: {model: string}."""
        import json as _json

        payload = server._json(body)
        model = str(payload.get("model") or "").strip()
        if not model:
            return HTTPStatus.BAD_REQUEST, {"error": "model id is required"}
        models = server._provider_models()
        if model not in models:
            return HTTPStatus.BAD_REQUEST, {"error": f"model {model!r} is not configured"}
        server.store.set_setting("llm.model", model)
        server.store.audit("provider_model_activated", {"model": model})
        return HTTPStatus.OK, {"provider": server._provider_payload()["provider"]}

    if parts[1:] == ["provider", "models", "refresh"] and method == "POST":
        """Re-read models from the environment/manifest, merging without dropping manual entries."""
        import json as _json
        import os as _os

        env_models = [m.strip() for m in _os.environ.get("RF_LLM_MODELS", "").split(",") if m.strip()]
        current = server._provider_models()
        merged: list[str] = []
        for name in env_models + current:
            if name not in merged:
                merged.append(name)
        server.store.set_setting("llm.models", _json.dumps(merged, ensure_ascii=False))
        server.store.audit("provider_models_refreshed", {"fromEnv": len(env_models), "total": len(merged)})
        return HTTPStatus.OK, {"provider": server._provider_payload()["provider"], "refreshed": len(env_models)}

    if parts[1:] == ["provider", "model", "test"] and method == "POST":
        """Test one specific model id through litellm without changing the active model."""
        import litellm
        from runtime.llm_provider import litellm_model

        payload = server._json(body)
        model = str(payload.get("model") or "").strip()
        if not model:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "error": "model id is required"}
        config = server._provider_factory()
        try:
            api_key = config.require_key()
        except ProviderError as error:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error)}
        # Build a config for the requested model, reusing base/key from the active config.
        from runtime.llm_provider import ProviderConfig
        target = ProviderConfig(
            name=config.name, base_url=config.base_url, model=model,
            key_env=config.key_env, api_key=api_key, key_source=config.key_source,
        )
        try:
            started = time.time()
            response = litellm.completion(
                model=litellm_model(target),
                messages=[{"role": "user", "content": "Reply with exactly: ok"}],
                api_key=api_key,
                api_base=config.base_url,
                max_tokens=16,
            )
            elapsed = round(time.time() - started, 3)
            content = ""
            try:
                content = str(response.choices[0].message.content or "")
            except (AttributeError, IndexError, TypeError):
                content = ""
            return HTTPStatus.OK, {"ok": True, "model": model, "elapsedSeconds": elapsed, "reply": content[:64]}
        except BOUNDARY_EXCEPTIONS as error:
            return HTTPStatus.OK, {"ok": False, "model": model, "error": f"{type(error).__name__}: {error}"}

    return HTTPStatus.NOT_FOUND, {"error": "unknown provider route"}

