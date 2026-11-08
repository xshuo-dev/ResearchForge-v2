"""Pytest fixtures for the cloud control plane.

A real PostgreSQL 16 server is started once per session (`runtime.cloud.pg`), a fresh
database is created per test module so tests never see each other's rows, and the
FastAPI app is mounted in-process with `TestClient` (no network needed, but the
database, SQL and transactions are all real).
"""

from __future__ import annotations

import base64
import pathlib
import secrets
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime.cloud import pg  # noqa: E402
from runtime.cloud.app import create_app  # noqa: E402
from runtime.cloud.db import migrate  # noqa: E402
from runtime.cloud.settings import Settings  # noqa: E402
from runtime.cloud.store import Database  # noqa: E402


@pytest.fixture(scope="session")
def pg_root(scratch_session):
    # The tmpdir plugin is disabled in this repo (see tests/conftest.py), so the
    # server data directory lives in the shared scratch area instead.
    root = scratch_session / "pgsrv"
    root.mkdir(parents=True, exist_ok=True)
    yield root
    pg.cleanup()


@pytest.fixture(scope="session")
def pg_uri(pg_root):
    return pg.uri_for(pg_root)


def _with_database(uri: str, name: str) -> str:
    head, _, _ = uri.rpartition("/")
    return f"{head}/{name}"


@pytest.fixture()
def database_url(pg_uri):
    import psycopg

    name = f"rf_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(pg_uri, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    url = _with_database(pg_uri, name).replace("postgresql://", "postgresql+psycopg://", 1)
    migrate(url)
    yield url
    with psycopg.connect(pg_uri, autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s", (name,)
        )
        conn.execute(f'DROP DATABASE IF EXISTS "{name}"')


@pytest.fixture()
def settings(database_url, scratch):
    return Settings(
        environment="test",
        database_url=database_url,
        master_key=secrets.token_bytes(32),
        allowed_origins=("http://localhost:5173",),
        data_dir=scratch / "cloud",
        object_store_dir=scratch / "cloud" / "objects",
        docs_enabled=True,
        rate_limit_per_minute=10_000,
        max_upload_bytes=1_048_576,
    )


@pytest.fixture()
def db(settings):
    database = Database(settings.database_url, pool_size=2, max_overflow=2)
    yield database
    database.close()


@pytest.fixture()
def app(settings, db):
    return create_app(settings, db=db)


@pytest.fixture()
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


class Account:
    """A logged-in browser session: cookies + CSRF header helper."""

    def __init__(self, client, email: str, password: str, workspace_id: str, user_id: str, csrf: str):
        self.client = client
        self.email = email
        self.password = password
        self.workspace_id = workspace_id
        self.user_id = user_id
        self.csrf = csrf

    def headers(self) -> dict:
        return {"x-rf-csrf": self.csrf}

    def post(self, path: str, json: dict | None = None):
        return self.client.post(path, json=json or {}, headers=self.headers())

    def get(self, path: str, params: dict | None = None):
        # Never pass an empty params dict: httpx would drop an inline query string.
        if params:
            return self.client.get(path, params=params)
        return self.client.get(path)


def login(client, email: str, password: str = "correct horse battery") -> "Account":
    """Log a *separate* cookie jar in and return an Account for it.

    The `account` fixture reuses one TestClient, so creating a second account on it
    would rotate the first account's session cookie. Multi-user tests must give each
    user its own client (see `other_client`) and then call this helper.
    """

    logged = client.post("/v1/auth/login", json={"email": email, "password": password})
    assert logged.status_code == 200, logged.text
    body = logged.json()
    return Account(client, email, password, body["workspaces"][0]["workspaceId"], body["userId"], body["csrfToken"])


@pytest.fixture()
def account(client):
    def _make(email: str | None = None, password: str = "correct horse battery") -> Account:
        address = email or f"user-{uuid.uuid4().hex[:8]}@example.test"
        created = client.post("/v1/auth/register", json={"email": address, "password": password})
        assert created.status_code == 202, created.text
        logged = client.post("/v1/auth/login", json={"email": address, "password": password})
        assert logged.status_code == 200, logged.text
        body = logged.json()
        workspace = body["workspaces"][0]["workspaceId"]
        return Account(client, address, password, workspace, body["userId"], body["csrfToken"])

    return _make


@pytest.fixture()
def other_client(app):
    """A second browser with its own cookie jar (multi-user tests)."""

    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


def new_public_key() -> tuple[str, str]:
    from runtime.cloud.security import new_device_keypair

    return new_device_keypair()


def rows(conn, statement: str, **params):
    """Run a named-parameter query through SQLAlchemy's text() construct.

    ``exec_driver_sql`` passes SQL straight to psycopg (``%s`` style), so named
    ``:params`` only work through ``text()``.
    """

    from sqlalchemy import text

    return conn.execute(text(statement), params)


def one(conn, statement: str, **params):
    result = rows(conn, statement, **params).fetchall()
    assert result, f"no rows for: {statement}"
    return result[0]


def fingerprint_of(public_key: str) -> str:
    from runtime.cloud.security import fingerprint

    return fingerprint(public_key)
