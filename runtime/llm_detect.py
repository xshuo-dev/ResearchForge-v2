"""Protocol auto-detection for custom provider Base URLs.

Probes `/models` with each supported protocol's auth style and returns the
first one that responds with a plausible model list. No secrets are logged.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


def probe_protocol(base_url: str, api_key: str, timeout: float = 8.0) -> dict[str, Any]:
    """Return {protocol, models, error} for the first working protocol."""
    base = str(base_url).strip().rstrip("/")
    if not base:
        return {"protocol": "", "models": [], "error": "base URL is required"}
    if not api_key:
        return {"protocol": "", "models": [], "error": "API key is required for detection"}

    attempts = [
        # (protocol, url suffix, header builder, list extractor)
        ("openai", "/models", lambda k: {"Authorization": f"Bearer {k}", "Accept": "application/json"},
         lambda p: [r.get("id") for r in p.get("data", []) if isinstance(r, dict) and r.get("id")]),
        ("anthropic", "/models", lambda k: {"x-api-key": k, "anthropic-version": "2023-06-01", "Accept": "application/json"},
         lambda p: [r.get("id") for r in p.get("data", []) if isinstance(r, dict) and r.get("id")]),
        ("gemini", "/models", lambda k: {"Accept": "application/json"},
         lambda p: [r.get("name", "").replace("models/", "") for r in p.get("models", []) if isinstance(r, dict) and r.get("name")]),
    ]

    last_error = ""
    for protocol, suffix, headers, extract in attempts:
        url = base + suffix
        if protocol == "gemini":
            url = f"{url}?key={api_key}"
        req = urllib.request.Request(url, headers=headers(api_key))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
            models = [str(m).strip() for m in extract(payload) if str(m).strip()]
            if models:
                return {"protocol": protocol, "models": models, "error": ""}
            last_error = f"{protocol}: no models in response"
        except (urllib.error.URLError, ValueError, OSError) as error:
            last_error = f"{protocol}: {type(error).__name__}: {error}"
    return {"protocol": "", "models": [], "error": last_error or "detection failed"}
