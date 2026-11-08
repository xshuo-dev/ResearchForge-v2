"""Database access and migrations for the cloud control plane.

Migrations are plain `.sql` files with `-- migrate:up` / `-- migrate:down` markers, so
they stay readable and can be reviewed without running Python. `apply()` is
idempotent, runs inside a transaction per file and records the filename in
`schema_migrations`; `rollback()` reverses the last applied file. Both directions are
exercised by `tests/cloud/test_migrations.py` against a real PostgreSQL server.
"""

from __future__ import annotations

import hashlib
import pathlib
import re
from typing import Iterable, List, Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

MIGRATIONS_DIR = pathlib.Path(__file__).with_name("migrations")
UP_MARK = "-- migrate:up"
DOWN_MARK = "-- migrate:down"

_SCHEMA_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename    text PRIMARY KEY,
    checksum    text NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
)
"""


class MigrationError(RuntimeError):
    pass


def engine_for(url: str, *, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    """Build an engine with an explicit pool (2C2G budget: 10 connections max)."""

    return create_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        pool_recycle=1800,
        future=True,
    )


def _split(path: pathlib.Path) -> tuple[str, str]:
    raw = path.read_text(encoding="utf-8")
    if UP_MARK not in raw or DOWN_MARK not in raw:
        raise MigrationError(f"{path.name} must contain both {UP_MARK} and {DOWN_MARK}")
    up_part, _, down_part = raw.partition(DOWN_MARK)
    up = up_part.split(UP_MARK, 1)[1]
    return up.strip(), down_part.strip()


def _checksum(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files() -> List[pathlib.Path]:
    return sorted(p for p in MIGRATIONS_DIR.glob("*.sql") if p.is_file())


def _statements(sql: str) -> Iterable[str]:
    for chunk in re.split(r";\s*\n", sql + "\n"):
        body = chunk.strip()
        if body:
            yield body


def apply(connection: Connection, *, only: Sequence[str] | None = None) -> List[str]:
    connection.execute(text(_SCHEMA_TABLE))
    done = {row[0] for row in connection.execute(text("SELECT filename FROM schema_migrations"))}
    applied: List[str] = []
    for path in _files():
        if path.name in done or (only is not None and path.name not in only):
            continue
        up, _ = _split(path)
        for statement in _statements(up):
            connection.execute(text(statement))
        connection.execute(
            text("INSERT INTO schema_migrations (filename, checksum) VALUES (:f, :c)"),
            {"f": path.name, "c": _checksum(path)},
        )
        applied.append(path.name)
    return applied


def rollback(connection: Connection, *, steps: int = 1) -> List[str]:
    connection.execute(text(_SCHEMA_TABLE))
    if steps < 1:
        raise MigrationError("rollback needs at least one step")
    rows = list(
        connection.execute(
            text("SELECT filename FROM schema_migrations ORDER BY filename DESC LIMIT :n"),
            {"n": steps},
        )
    )
    undone: List[str] = []
    for (filename,) in rows:
        path = MIGRATIONS_DIR / filename
        if not path.is_file():
            raise MigrationError(f"{filename} is recorded but missing on disk")
        _, down = _split(path)
        for statement in _statements(down):
            connection.execute(text(statement))
        connection.execute(
            text("DELETE FROM schema_migrations WHERE filename = :f"), {"f": filename}
        )
        undone.append(filename)
    if not undone:
        # Silently doing nothing hides a misconfigured deploy; refuse instead.
        raise MigrationError("there is nothing to roll back")
    return undone


def migrate(url: str, *, steps: int | None = None) -> List[str]:
    """Convenience wrapper: apply (or when `steps` is negative, roll back)."""

    engine = engine_for(url)
    try:
        with engine.begin() as connection:
            if steps is not None and steps < 0:
                return rollback(connection, steps=-steps)
            return apply(connection)
    finally:
        engine.dispose()


def pending(url: str) -> List[str]:
    engine = engine_for(url)
    try:
        with engine.connect() as connection:
            connection.execute(text(_SCHEMA_TABLE))
            connection.commit()
            done = {row[0] for row in connection.execute(text("SELECT filename FROM schema_migrations"))}
        return [p.name for p in _files() if p.name not in done]
    finally:
        engine.dispose()
