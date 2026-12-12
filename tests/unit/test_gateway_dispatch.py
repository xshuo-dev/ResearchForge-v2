"""Regression tests for sidecar dispatch of /v1/providers and /v1/gateway.

Previously the server only routed parts[1]=="provider" to _provider(), so the
registry (/providers) and gateway (/gateway) routes were unreachable in a real
sidecar even though unit tests called the handlers directly.
"""
from __future__ import annotations

from pathlib import Path


def test_dispatch_source_includes_providers_and_gateway():
    src = Path("runtime/sidecar/server.py").read_text(encoding="utf-8")
    assert '["providers"], ["gateway"]' in src, "dispatch must route plural registry + gateway to _provider"


def test_registry_mounts_in_provider_handler():
    src = Path("runtime/sidecar/routes_provider.py").read_text(encoding="utf-8")
    assert 'parts[1] == "providers"' in src
    assert 'parts[1] == "gateway"' in src


def test_gateway_module_has_chat_completions():
    src = Path("runtime/sidecar/routes_gateway.py").read_text(encoding="utf-8")
    assert '["chat", "completions"]' in src
    assert '["models"]' in src
