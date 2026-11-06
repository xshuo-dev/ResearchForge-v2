"""LLM provider resolution for ResearchForge.

The product default is the DeepSeek official API. The key is only ever read from
the environment (``DEEPSEEK_API_KEY``); the DSH credentials file is kept as a
development fallback so that local probes keep working without exporting the
variable in every shell. Nothing here writes a key to disk or to a log line.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"
DEEPSEEK_KEY_ENV = "DEEPSEEK_API_KEY"
CREDENTIALS_PATH = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".dsh" / ".credentials.yaml"

_KEY_RE = re.compile(r"""^\s*%s\s*:\s*(\S+)\s*$""" % DEEPSEEK_KEY_ENV, re.M)


class ProviderError(RuntimeError):
    """The provider configuration cannot be satisfied."""


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    model: str
    key_env: str
    api_key: str = ""
    key_source: str = "unset"

    def describe(self) -> dict[str, object]:
        """A mask that is safe to log, print and store in evidence files."""
        return {
            "provider": self.name,
            "baseUrl": self.base_url,
            "model": self.model,
            "keyEnv": self.key_env,
            "keySource": self.key_source,
            "keyPresent": bool(self.api_key),
            "keyLength": len(self.api_key),
            "keyPrefix": (self.api_key[:3] + "...") if self.api_key else "",
        }

    def require_key(self) -> str:
        if not self.api_key:
            raise ProviderError(
                f"{self.key_env} is not set; export it before running a real agent turn"
            )
        return self.api_key


def _from_credentials_file(key_env: str) -> str:
    if not CREDENTIALS_PATH.exists():
        return ""
    text = CREDENTIALS_PATH.read_text(encoding="utf-8", errors="replace")
    match = _KEY_RE.search(text)
    return match.group(1).strip("\"'") if match else ""


def resolve_provider(env: dict[str, str] | None = None) -> ProviderConfig:
    """Environment first, then the DSH credentials refs file (dev fallback)."""
    env = os.environ if env is None else env
    name = env.get("RF_LLM_PROVIDER", "deepseek")
    base_url = env.get("RF_LLM_BASE_URL", DEEPSEEK_BASE_URL).rstrip("/")
    model = env.get("RF_LLM_MODEL", DEEPSEEK_MODEL)
    key_env = env.get("RF_LLM_KEY_ENV", DEEPSEEK_KEY_ENV)

    api_key = env.get(key_env, "").strip()
    source = "process env"
    if not api_key:
        api_key = _from_credentials_file(key_env)
        source = "dsh credentials ref" if api_key else "unset"
    return ProviderConfig(name=name, base_url=base_url, model=model, key_env=key_env,
                          api_key=api_key, key_source=source)


def litellm_model(config: ProviderConfig) -> str:
    """LiteLLM needs the provider prefix; a bare ``deepseek-flash`` is ambiguous."""
    return config.model if "/" in config.model else f"openai/{config.model}"
