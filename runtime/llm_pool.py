"""Runtime account-pool failover for LLM completions (Magpie-style).

The key idea: when one account is rate-limited / out of quota, transparently
retry the same request with the next account in the pool. This module owns the
retry loop; callers just pass a ProviderConfig and litellm kwargs.

Design constraints
------------------
* No secret is logged. Only account ids and key prefixes appear in events.
* The pool is opt-in: when no multi-account registry exists we delegate to a
  plain litellm.completion so legacy behaviour is byte-for-byte unchanged.
* Retry is bounded by the number of accounts; exhausted accounts are marked in
  an in-memory cooldown map so a later request does not immediately retry them.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

from runtime.llm_provider import ProviderConfig, litellm_model

_log = logging.getLogger(__name__)

# Error signatures that mean "this account is unusable right now".
_RATE_LIMIT_HINTS = (
    "429", "rate limit", "rate_limit", "ratelimit", "quota", "exhausted",
    "insufficient balance", "insufficient_balance", "overload", "too many requests",
)
_COOLDOWN_SECONDS = 300  # 5 minutes before an exhausted account is reconsidered


@dataclass
class FailoverEvent:
    account_id: str
    model: str
    reason: str


class AccountCooldown:
    """Tracks accounts temporarily marked as exhausted."""

    def __init__(self, cooldown: float = _COOLDOWN_SECONDS) -> None:
        self.cooldown = cooldown
        self._until: dict[str, float] = {}
        self._last_reason: dict[str, str] = {}

    def mark(self, account_id: str, reason: str) -> None:
        self._until[account_id] = time.monotonic() + self.cooldown
        self._last_reason[account_id] = reason
        _log.info("account %s cooling down for %ss: %s", account_id, self.cooldown, reason)

    def is_cooling(self, account_id: str) -> bool:
        until = self._until.get(account_id, 0.0)
        if until <= time.monotonic():
            self._until.pop(account_id, None)
            return False
        return True

    def clear(self, account_id: str) -> None:
        self._until.pop(account_id, None)
        self._last_reason.pop(account_id, None)

    def reason(self, account_id: str) -> str:
        return self._last_reason.get(account_id, "")


def is_rate_limit(error: BaseException) -> bool:
    text = f"{type(error).__name__}: {error}".lower()
    return any(hint in text for hint in _RATE_LIMIT_HINTS)


def _is_rate_limit_error(error: BaseException) -> bool:
    return is_rate_limit(error)


def invoke(
    complete: Callable[..., Any], **kwargs: Any
) -> tuple[Any | None, BaseException | None]:
    """Call a completion backend, returning (response, error) without raising."""
    try:
        return complete(**kwargs), None
    except Exception as error:
        return None, error


class PooledCompletion:
    """A litellm.completion-compatible callable with account failover."""

    def __init__(
        self,
        store: Any,
        secrets: Any,
        *,
        complete: Callable[..., Any] | None = None,
        cooldown: AccountCooldown | None = None,
    ) -> None:
        self.store = store
        self.secrets = secrets
        self._complete = complete
        self.cooldown = cooldown or AccountCooldown()
        self.events: list[FailoverEvent] = []

    def _litellm(self, **kwargs: Any) -> Any:
        if self._complete is not None:
            return self._complete(**kwargs)
        import litellm
        return litellm.completion(**kwargs)

    def _candidates(self, config: ProviderConfig) -> list[tuple[str, str, str]]:
        """Return (account_id, key, model) candidates, active account first."""
        try:
            from runtime import llm_registry as reg
            providers = reg.providers(self.store, None)
            accounts = reg.accounts(self.store, self.secrets)
            if not providers or not accounts:
                return []
            ap, aa = reg.active_ids(self.store)
            pool = [a for a in accounts if not ap or a.get("providerId") == ap]
            ordered = sorted(pool, key=lambda a: 0 if a.get("id") == aa else 1)
            candidates: list[tuple[str, str, str]] = []
            for acc in ordered:
                key = self.secrets.get("llm-account", acc["id"]) or ""
                if not key or self.cooldown.is_cooling(acc["id"]):
                    continue
                provider = next((p for p in providers if p.get("id") == acc.get("providerId")), None)
                models = (provider or {}).get("selectedModels") or (provider or {}).get("models") or [config.model]
                model = config.model if config.model in models else (models[0] if models else config.model)
                candidates.append((acc["id"], key, model))
            return candidates
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            return []

    def __call__(self, config: ProviderConfig, messages: list[dict[str, str]], **kwargs: Any) -> Any:
        candidates = self._candidates(config)
        if not candidates:
            # No pool: plain call, preserve legacy behaviour.
            return self._litellm(
                model=litellm_model(config), messages=messages,
                api_key=config.require_key(), api_base=config.base_url, **kwargs,
            )

        base = kwargs.pop("api_base", None) or config.base_url
        last_error: BaseException | None = None
        for account_id, key, model in candidates:
            response, error = invoke(self._litellm, **{
                "model": model if "/" in model else litellm_model(ProviderConfig(
                    name=config.name, base_url=base, model=model,
                    key_env=config.key_env, api_key=key,
                )),
                "messages": messages, "api_key": key, "api_base": base, **kwargs,
            })
            if error is None:
                self.cooldown.clear(account_id)
                return response
            last_error = error
            if _is_rate_limit_error(error):
                self.cooldown.mark(account_id, str(error)[:200])
                self.events.append(FailoverEvent(account_id, model, str(error)[:120]))
                _log.warning("account %s rate-limited; failing over", account_id)
                continue
            raise error  # non-rate-limit errors are real bugs/validation issues
        raise RuntimeError(f"all {len(candidates)} pooled accounts are rate-limited") from last_error


def make_failover_complete(store: Any, secrets: Any) -> Callable[..., Any]:
    """Factory for injecting a pooled completion callable into agents."""
    return PooledCompletion(store, secrets)
