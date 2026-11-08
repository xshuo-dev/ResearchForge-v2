"""Helpers shared by the cloud tests.

They live here rather than in conftest.py because `from conftest import X` resolves
through `sys.modules["conftest"]`, which is whichever conftest pytest imported first.
"""

from __future__ import annotations

import base64
import dataclasses
from typing import Any

from sqlalchemy import text as sql_text

from runtime.cloud.security import fingerprint, new_device_keypair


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
