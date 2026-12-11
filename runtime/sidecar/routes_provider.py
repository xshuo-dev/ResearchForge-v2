"""Moved out of server.py; `server` is the Sidecar instance."""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: Any, parts: Any, query: Any, body: Any):
    """Body of Sidecar._provider."""
    """Safe LLM provider configuration: masked status, DPAPI-protected key store."""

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

    return HTTPStatus.NOT_FOUND, {"error": "unknown provider route"}

