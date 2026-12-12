"""Tests for protocol detection."""
from __future__ import annotations

import runtime.llm_detect as ld


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def test_no_base_url():
    result = ld.probe_protocol("", "key")
    assert result["protocol"] == "" and "base URL" in result["error"]


def test_no_key():
    result = ld.probe_protocol("https://api.example.com", "")
    assert result["protocol"] == "" and "API key" in result["error"]


def test_openai_style(monkeypatch):
    calls = []
    def fake_urlopen(req, timeout):
        calls.append(req.full_url)
        return FakeResponse(b'{"data": [{"id": "model-1"}, {"id": "model-2"}]}')
    monkeypatch.setattr(ld.urllib.request, "urlopen", fake_urlopen)

    result = ld.probe_protocol("https://api.example.com/v1/", "sk-test")
    assert result["protocol"] == "openai"
    assert result["models"] == ["model-1", "model-2"]
    assert calls[0] == "https://api.example.com/v1/models"


def test_anthropic_style(monkeypatch):
    def fake_urlopen(req, timeout):
        if any(k.lower() == "x-api-key" for k in req.headers):
            return FakeResponse(b'{"data": [{"id": "claude-3"}]}')
        return FakeResponse(b'{"data": []}')
    monkeypatch.setattr(ld.urllib.request, "urlopen", fake_urlopen)

    result = ld.probe_protocol("https://api.anthropic.com", "sk-ant-xxx")
    assert result["protocol"] == "anthropic"
    assert result["models"] == ["claude-3"]


def test_gemini_style(monkeypatch):
    def fake_urlopen(req, timeout):
        if "key=" in req.full_url:
            return FakeResponse(b'{"models": [{"name": "models/gemini-pro"}]}')
        return FakeResponse(b'{"data": []}')
    monkeypatch.setattr(ld.urllib.request, "urlopen", fake_urlopen)

    result = ld.probe_protocol("https://generativelanguage.googleapis.com/v1beta", "key123")
    assert result["protocol"] == "gemini"
    assert result["models"] == ["gemini-pro"]


def test_all_fail(monkeypatch):
    import urllib.error
    def fake_urlopen(req, timeout):
        raise urllib.error.URLError("connection refused")
    monkeypatch.setattr(ld.urllib.request, "urlopen", fake_urlopen)

    result = ld.probe_protocol("https://bad.example.com", "key")
    assert result["protocol"] == ""
    assert "connection refused" in result["error"]
