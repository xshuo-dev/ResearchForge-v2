"""Thin data-access layer: one engine, explicit transactions, no ORM magic.

The control plane is small enough that hand-written SQL is easier to audit than an
ORM, and it keeps every query visibly tenant-scoped (`WHERE workspace_id = ...`).
"""

from __future__ import annotations
import logging
import sys

import contextlib
import pathlib
import uuid
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Sequence

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, Row

from .db import engine_for
from .settings import Settings



_log = logging.getLogger(__name__)
class StoreError(RuntimeError):
    pass


class NotFound(StoreError):
    pass


class Conflict(StoreError):
    pass


def new_id() -> str:
    return str(uuid.uuid4())


@dataclass
class Database:
    """Owns the engine; `begin()` is the only way to touch the database."""

    url: str
    pool_size: int = 5
    max_overflow: int = 5
    _engine: Engine | None = None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = engine_for(
                self.url, pool_size=self.pool_size, max_overflow=self.max_overflow
            )
        return self._engine

    @contextlib.contextmanager
    def begin(self) -> Iterator[Connection]:
        connection = self.engine.connect()
        transaction = connection.begin()
        try:
            yield connection
            transaction.commit()
        except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 62, sys.exc_info()[1])
            transaction.rollback()
            raise
        finally:
            connection.close()

    @contextlib.contextmanager
    def read(self) -> Iterator[Connection]:
        connection = self.engine.connect()
        try:
            yield connection
        finally:
            connection.close()

    def close(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None


def row_to_dict(row: Row | None) -> dict[str, Any] | None:
    return None if row is None else dict(row._mapping)


def rows_to_dicts(rows: Sequence[Row]) -> list[dict[str, Any]]:
    return [dict(row._mapping) for row in rows]


def fetch_one(connection: Connection, sql: str, params: Mapping[str, Any] | None = None) -> dict | None:
    return row_to_dict(connection.execute(text(sql), dict(params or {})).fetchone())


def fetch_all(connection: Connection, sql: str, params: Mapping[str, Any] | None = None) -> list[dict]:
    return rows_to_dicts(list(connection.execute(text(sql), dict(params or {}))))


def scalar(connection: Connection, sql: str, params: Mapping[str, Any] | None = None) -> Any:
    return connection.execute(text(sql), dict(params or {})).scalar()


def execute(connection: Connection, sql: str, params: Mapping[str, Any] | None = None) -> int:
    return connection.execute(text(sql), dict(params or {})).rowcount


def object_path(root: pathlib.Path, workspace_id: str, key: str) -> pathlib.Path:
    """Resolve an object key inside the store; refuse anything that escapes."""

    base = (root / workspace_id).resolve()
    target = (base / key).resolve()
    if base != target and base not in target.parents:
        raise StoreError("object key escapes the workspace prefix")
    return target
