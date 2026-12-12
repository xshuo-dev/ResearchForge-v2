"""Multi-provider / multi-account registry routes.

Mounted from routes_provider.handle for paths under /v1/providers/*.
All metadata is JSON in settings; keys stay in the protected SecretStore.
"""
from __future__ import annotations

from http import HTTPStatus
from typing import Any

from runtime import llm_registry as reg
from runtime.security.secrets import SecretError


def _err(message: str, status: int = 400):
    return status, {"error": message}


def handle(server: Any, method: str, parts: list[str], query: dict, body: bytes):
    """parts is the full path split; routes begin at parts[1] == 'providers'."""
    store, secrets = server.store, server.secrets
    tail = parts[2:]  # e.g. [] for /providers, ['deepseek','models'] etc.

    # GET /providers -> full registry snapshot
    if not tail and method == "GET":
        ap, aa = reg.active_ids(store)
        return HTTPStatus.OK, {
            "providers": reg.providers(store, secrets),
            "accounts": reg.accounts(store, secrets),
            "activeProviderId": ap,
            "activeAccountId": aa,
        }

    # POST /providers/detect -> auto-detect protocol from a Base URL
    if len(tail) == 1 and tail[0] == "detect" and method == "POST":
        from runtime.llm_detect import probe_protocol

        payload = server._json(body)
        result = probe_protocol(
            str(payload.get("baseUrl") or ""),
            str(payload.get("apiKey") or ""),
        )
        return HTTPStatus.OK, result

    # POST /providers -> add custom provider
    if not tail and method == "POST":
        payload = server._json(body)
        try:
            provider = reg.add_provider(
                store,
                str(payload.get("name") or ""),
                str(payload.get("baseUrl") or ""),
                str(payload.get("protocol") or "openai"),
                payload.get("models") or [],
            )
        except reg.RegistryError as error:
            return _err(str(error))
        store.audit("provider_added", {"id": provider["id"], "name": provider["name"]})
        return HTTPStatus.OK, {"provider": provider}

    # DELETE /providers/{id}
    if len(tail) == 1 and method == "DELETE":
        reg.remove_provider(store, secrets, tail[0])
        store.audit("provider_removed", {"id": tail[0]})
        return HTTPStatus.OK, {"ok": True}

    # POST /providers/{id}/activate
    if len(tail) == 2 and tail[1] == "activate" and method == "POST":
        if not any(p.get("id") == tail[0] for p in reg.providers(store, secrets)):
            return _err(f"unknown provider: {tail[0]}", 404)
        store.set_setting(reg.ACTIVE_PROVIDER_KEY, tail[0])
        # Also activate an account belonging to this provider.
        accs = [a for a in reg.accounts(store, secrets) if a.get("providerId") == tail[0]]
        if accs:
            store.set_setting(reg.ACTIVE_ACCOUNT_KEY, accs[0]["id"])
        return HTTPStatus.OK, {"activeProviderId": tail[0]}

    # GET /providers/{id}/models -> fetch model list from the provider API
    if len(tail) == 2 and tail[1] == "models" and method == "GET":
        provider = next((p for p in reg.providers(store, secrets) if p.get("id") == tail[0]), None)
        if not provider:
            return _err(f"unknown provider: {tail[0]}", 404)
        fetched, error = _fetch_models(provider, secrets, store)
        if error:
            return HTTPStatus.OK, {"models": provider.get("models", []), "error": error, "fetched": 0}
        # Merge fetched models into the provider's catalogue (do not drop manual ones).
        merged = list(provider.get("models", []))
        for m in fetched:
            if m not in merged:
                merged.append(m)
        provider["models"] = merged
        # Newly fetched models are selected by default so they appear in the
        # conversation model selector immediately (Magpie-style convenience).
        selected = list(provider.get("selectedModels", []))
        for m in fetched:
            if m not in selected:
                selected.append(m)
        provider["selectedModels"] = selected
        data = reg.providers(store, secrets)
        for i, p in enumerate(data):
            if p.get("id") == provider["id"]:
                data[i] = provider
        reg._save(store, reg.PROVIDERS_KEY, data)
        return HTTPStatus.OK, {"models": merged, "fetched": len(fetched)}

    # POST /providers/{id}/models/activate -> set the active model for this provider
    if len(tail) == 3 and tail[1] == "models" and tail[2] == "activate" and method == "POST":
        payload = server._json(body)
        model = str(payload.get("model") or "").strip()
        provider = next((p for p in reg.providers(store, secrets) if p.get("id") == tail[0]), None)
        if not provider:
            return _err(f"unknown provider: {tail[0]}", 404)
        if not model:
            return _err("model is required")
        if model not in (provider.get("selectedModels") or provider.get("models") or []):
            return _err(f"model {model!r} is not selected for this provider")
        store.set_setting("llm.model", model)
        store.set_setting(reg.ACTIVE_PROVIDER_KEY, tail[0])
        accs = [a for a in reg.accounts(store, secrets) if a.get("providerId") == tail[0]]
        if accs:
            store.set_setting(reg.ACTIVE_ACCOUNT_KEY, accs[0]["id"])
        store.audit("model_activated", {"providerId": tail[0], "model": model})
        return HTTPStatus.OK, {"activeModel": model, "activeProviderId": tail[0]}

    # POST /providers/{id}/models -> reconcile selected models
    if len(tail) == 2 and tail[1] == "models" and method == "POST":
        payload = server._json(body)
        selected = [str(m).strip() for m in (payload.get("models") or []) if str(m).strip()]
        data = reg.providers(store, secrets)
        provider = next((p for p in data if p.get("id") == tail[0]), None)
        if not provider:
            return _err(f"unknown provider: {tail[0]}", 404)
        provider["selectedModels"] = selected
        for m in selected:
            if m not in provider.get("models", []):
                provider["models"].append(m)
        reg._save(store, reg.PROVIDERS_KEY, data)
        return HTTPStatus.OK, {"provider": provider}

    # POST /providers/{id}/accounts -> add a key/account
    if len(tail) == 2 and tail[1] == "accounts" and method == "POST":
        payload = server._json(body)
        try:
            acc = reg.add_account(
                store, secrets, tail[0],
                str(payload.get("label") or ""), str(payload.get("apiKey") or ""),
            )
        except (reg.RegistryError, SecretError) as error:
            return _err(str(error))
        return HTTPStatus.OK, {"account": acc}

    # DELETE /providers/{pid}/accounts/{aid}
    if len(tail) == 3 and tail[1] == "accounts" and method == "DELETE":
        reg.remove_account(store, secrets, tail[2])
        return HTTPStatus.OK, {"ok": True}

    # POST /providers/{pid}/accounts/{aid}/activate
    if len(tail) == 4 and tail[1] == "accounts" and tail[3] == "activate" and method == "POST":
        acc = next((a for a in reg.accounts(store, secrets) if a.get("id") == tail[2]), None)
        if not acc:
            return _err(f"unknown account: {tail[2]}", 404)
        store.set_setting(reg.ACTIVE_ACCOUNT_KEY, tail[2])
        store.set_setting(reg.ACTIVE_PROVIDER_KEY, acc["providerId"])
        return HTTPStatus.OK, {"activeAccountId": tail[2]}

    # POST /providers/{pid}/accounts/{aid}/models/{model}/test -> test one account+model
    if len(tail) == 6 and tail[1] == "accounts" and tail[3] == "models" and tail[5] == "test" and method == "POST":
        provider = next((p for p in reg.providers(store, secrets) if p.get("id") == tail[0]), None)
        acc = next((a for a in reg.accounts(store, secrets) if a.get("id") == tail[2]), None)
        if not provider or not acc:
            return _err("unknown provider or account", 404)
        key = secrets.get("llm-account", acc["id"])
        if not key:
            return HTTPStatus.OK, {"ok": False, "error": "no stored key for this account"}
        return _test_one(provider, acc, key, tail[4])
    return HTTPStatus.NOT_FOUND, {"error": "unknown provider registry route"}


def _fetch_models(provider: dict, secrets: Any, store: Any) -> tuple[list[str], str]:
    """Fetch /v1/models from the provider using the active account key."""
    import json as _json
    import urllib.error
    import urllib.request

    ap, aa = reg.active_ids(store)
    key = ""
    if ap == provider["id"] and aa:
        key = secrets.get("llm-account", aa) or ""
    if not key:
        key = secrets.get("llm", "api_key") or ""
    if not key:
        import os
        key = os.environ.get("DEEPSEEK_API_KEY", "").strip()

    base = str(provider.get("baseUrl", "")).rstrip("/")
    if not base:
        return [], "provider has no base URL"
    url = base + "/models" if not base.endswith("/models") else base
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            payload = _json.loads(response.read().decode("utf-8", "replace"))
        rows = payload.get("data", []) if isinstance(payload, dict) else []
        return [str(row.get("id", "")).strip() for row in rows if isinstance(row, dict) and row.get("id")], ""
    except (urllib.error.URLError, ValueError, OSError) as error:
        return [], f"fetch failed: {type(error).__name__}: {error}"


def _test_one(provider: dict, acc: dict, key: str, model: str):
    """Run a real litellm completion against a provider/account/model."""
    try:
        import litellm
        from runtime.llm_provider import litellm_model
        from runtime.sidecar.boundary import BOUNDARY_EXCEPTIONS
    except ImportError as error:
        return HTTPStatus.OK, {"ok": False, "error": f"runtime unavailable: {error}"}

    protocol = provider.get("protocol", "openai")
    base = str(provider.get("baseUrl", "")).rstrip("/")
    if protocol == "anthropic":
        prefix = "anthropic/"
    elif protocol == "gemini":
        prefix = "gemini/"
    else:
        prefix = "openai/"
    model_id = model or (provider.get("selectedModels") or provider.get("models") or [""])[0]
    full_model = model_id if "/" in model_id else f"{prefix}{model_id}"
    try:
        started = __import__("time").time()
        response = litellm.completion(
            model=full_model,
            messages=[{"role": "user", "content": "Reply with exactly: ok"}],
            api_key=key,
            api_base=base,
            max_tokens=16,
        )
        elapsed = round(__import__("time").time() - started, 3)
        try:
            reply = str(response.choices[0].message.content or "")[:64]
        except (AttributeError, IndexError, TypeError):
            reply = ""
        return HTTPStatus.OK, {"ok": True, "accountId": acc["id"], "model": model_id,
                               "elapsedSeconds": elapsed, "reply": reply}
    except BOUNDARY_EXCEPTIONS as error:
        return HTTPStatus.OK, {"ok": False, "accountId": acc["id"], "model": model_id,
                               "error": f"{type(error).__name__}: {error}"}
