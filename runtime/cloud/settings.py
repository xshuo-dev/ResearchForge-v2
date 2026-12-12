"""Settings for the cloud control plane.

Everything is explicit and boring on purpose: no debug-by-default, no wildcard CORS,
no secret baked into the repository. Secrets come from the environment; the only
generated values are test-only ones (see `tests/cloud/conftest.py`).
"""

from __future__ import annotations
import logging
import sys

import os
import pathlib
import secrets
from dataclasses import dataclass, field, replace
from typing import Tuple

DEFAULT_SESSION_MINUTES = 60 * 24 * 7
DEFAULT_CSRF_MINUTES = 60 * 12
DEFAULT_MAX_BODY_BYTES = 1_048_576  # 1 MiB: JSON control-plane payloads only



_log = logging.getLogger(__name__)
class ConfigError(RuntimeError):
    """Raised when the process would start with unsafe defaults in production."""


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Immutable settings object; `with_()` returns a modified copy for tests."""

    environment: str = "development"
    database_url: str = ""
    master_key: bytes = b""
    session_minutes: int = DEFAULT_SESSION_MINUTES
    csrf_minutes: int = DEFAULT_CSRF_MINUTES
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    allowed_origins: Tuple[str, ...] = ()
    debug: bool = False
    docs_enabled: bool = True
    cookie_secure: bool = False
    cookie_name: str = "rf_session"
    csrf_cookie_name: str = "rf_csrf"
    csrf_header_name: str = "x-rf-csrf"
    rate_limit_per_minute: int = 120
    login_attempts_per_15m: int = 10
    data_dir: pathlib.Path = pathlib.Path(".tools/cloud")
    object_store_dir: pathlib.Path = pathlib.Path(".tools/cloud/objects")
    max_upload_bytes: int = 52_428_800
    # Operator accounts may review market submissions and triage abuse reports. This is a
    # deployment allowlist rather than a database role: an operator is a person the
    # deployment owner named, and revoking access means editing RF_OPERATOR_EMAILS.
    operator_emails: Tuple[str, ...] = ()
    allowed_upload_types: Tuple[str, ...] = (
        "text/csv",
        "text/plain",
        "text/markdown",
        "image/png",
        "image/jpeg",
        "application/json",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    # -- construction -----------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    def with_(self, **changes) -> "Settings":
        return replace(self, **changes)

    def validate(self) -> None:
        if not self.master_key:
            raise ConfigError("RF_MASTER_KEY is required (32 random bytes, base64)")
        if len(self.master_key) < 32:
            raise ConfigError("RF_MASTER_KEY must decode to at least 32 bytes")
        if not self.database_url:
            raise ConfigError("RF_DATABASE_URL is required")
        if self.is_production:
            if self.debug:
                raise ConfigError("debug must stay off in production")
            if not self.cookie_secure:
                raise ConfigError("session cookies must be Secure in production")
            if "*" in self.allowed_origins:
                raise ConfigError("wildcard CORS is refused in production")
            if not self.allowed_origins:
                raise ConfigError("allowed origins are required in production")

    def describe(self) -> dict:
        """Safe description for `/healthz` and logs - never the key itself."""

        return {
            "environment": self.environment,
            "debug": self.debug,
            "docs_enabled": self.docs_enabled,
            "cookie_secure": self.cookie_secure,
            "database": _redact_url(self.database_url),
            "allowed_origins": list(self.allowed_origins),
            "max_body_bytes": self.max_body_bytes,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "operators": len(self.operator_emails),
            "master_key_bytes": len(self.master_key),
        }


def _redact_url(url: str) -> str:
    if "@" not in url:
        return url
    head, _, tail = url.partition("://")
    _, _, rest = tail.partition("@")
    user = tail.split(":", 1)[0]
    return f"{head}://{user}:***@{rest}"


def load_settings(env: dict | None = None) -> Settings:
    """Read settings from the environment (`env` overrides for tests)."""

    source = dict(os.environ if env is None else env)
    import base64

    def _env_int(name: str, default: int) -> int:
        raw = source.get(name, "")
        try:
            return int(raw) if str(raw).strip() else default
        except (TypeError, ValueError):
            raise ConfigError(f"{name} must be an integer, got {raw!r}") from None

    raw_key = source.get("RF_MASTER_KEY", "")
    try:
        master_key = base64.b64decode(raw_key, validate=True) if raw_key else b""
    except Exception as exc:  # noqa: BLE001 - report, do not leak the value
        _log.debug("suppressed exception at %s:%d: %s", __name__, 136, sys.exc_info()[1])
        raise ConfigError(f"RF_MASTER_KEY is not valid base64: {exc}") from None

    origins = tuple(
        item.strip() for item in source.get("RF_ALLOWED_ORIGINS", "").split(",") if item.strip()
    )
    environment = source.get("RF_ENV", "development")

    return Settings(
        environment=environment,
        database_url=source.get("RF_DATABASE_URL", ""),
        master_key=master_key,
        session_minutes=_env_int("RF_SESSION_MINUTES", DEFAULT_SESSION_MINUTES),
        csrf_minutes=_env_int("RF_CSRF_MINUTES", DEFAULT_CSRF_MINUTES),
        max_body_bytes=_env_int("RF_MAX_BODY_BYTES", DEFAULT_MAX_BODY_BYTES),
        allowed_origins=origins,
        debug=_env_flag("RF_DEBUG", False),
        docs_enabled=source.get("RF_DOCS", "on").strip().lower() not in {"0", "off", "false", "no"},
        cookie_secure=_env_flag("RF_COOKIE_SECURE", environment.lower() in {"production", "prod"}),
        rate_limit_per_minute=_env_int("RF_RATE_LIMIT", 120),
        login_attempts_per_15m=_env_int("RF_LOGIN_ATTEMPTS", 10),
        data_dir=pathlib.Path(source.get("RF_CLOUD_DATA", ".tools/cloud")),
        object_store_dir=pathlib.Path(source.get("RF_CLOUD_OBJECTS", ".tools/cloud/objects")),
        max_upload_bytes=_env_int("RF_MAX_UPLOAD", 52_428_800),
        operator_emails=tuple(
            item.strip().lower()
            for item in source.get("RF_OPERATOR_EMAILS", "").split(",")
            if item.strip()
        ),
    )


def generate_master_key() -> str:
    """Base64 master key for local runs (never used to seed a real deployment)."""

    import base64

    return base64.b64encode(secrets.token_bytes(32)).decode()
