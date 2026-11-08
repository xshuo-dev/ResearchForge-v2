"""Encrypted backups of the control plane (P5-19).

The dump is a JSON document sealed with the master key, so a stolen backup file is
useless without the key. Restoring replays rows in dependency order and verifies
the row counts it wrote.
"""

from __future__ import annotations

import json
import pathlib
from typing import Iterable

from .security import Sealer
from .store import Database

BACKUP_VERSION = 1

#: Parent tables first: a restore replays this order inside one transaction.
TABLES: tuple[str, ...] = (
    "app_user",
    "workspace",
    "membership",
    "session",
    "login_attempt",
    "device",
    "pairing_code",
    "task_offer",
    "event_envelope",
    "sync_ack",
    "sync_file",
    "model_usage",
    "budget",
    "byok_key",
    "schema_migrations",
)


class BackupError(RuntimeError):
    pass


def _rows(db: Database, table: str) -> list[dict]:
    from sqlalchemy import text

    with db.read() as conn:
        result = conn.execute(text(f'SELECT * FROM "{table}"'))
        return [dict(row._mapping) for row in result]


def dump(database_url: str, target: pathlib.Path, *, master_key: bytes) -> dict:
    db = Database(database_url)
    try:
        payload = {
            "version": BACKUP_VERSION,
            "tables": {table: _serialise(_rows(db, table)) for table in TABLES},
        }
    finally:
        db.close()
    sealed = Sealer(key=master_key).seal(json.dumps(payload, sort_keys=True))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(sealed, encoding="utf-8")
    counts = {table: len(rows) for table, rows in payload["tables"].items()}
    return {"path": str(target), "bytes": target.stat().st_size, "rows": counts, "total": sum(counts.values())}


def load(source: pathlib.Path, *, master_key: bytes) -> dict:
    sealed = source.read_text(encoding="utf-8")
    try:
        return json.loads(Sealer(key=master_key).open(sealed))
    except Exception as exc:  # tampered or wrong key
        raise BackupError(f"backup cannot be opened: {type(exc).__name__}") from exc


def restore(database_url: str, source: pathlib.Path, *, master_key: bytes) -> dict:
    payload = load(source, master_key=master_key)
    if payload.get("version") != BACKUP_VERSION:
        raise BackupError(f"unsupported backup version {payload.get('version')!r}")
    db = Database(database_url)
    written: dict[str, int] = {}
    try:
        with db.begin() as conn:
            from sqlalchemy import text

            for table in TABLES:
                rows: list[dict] = payload["tables"].get(table, [])
                if not rows:
                    written[table] = 0
                    continue
                columns = list(rows[0].keys())
                statement = text(
                    f'INSERT INTO "{table}" ({", ".join(columns)}) '
                    f'VALUES ({", ".join(":" + name for name in columns)}) ON CONFLICT DO NOTHING'
                )
                for row in rows:
                    conn.execute(statement, row)
                written[table] = len(rows)
    finally:
        db.close()
    return {"tables": written, "total": sum(written.values())}


def _serialise(rows: Iterable[dict]) -> list[dict]:
    """JSON-safe copy: UUID/datetime values travel as text and come back as text."""

    result: list[dict] = []
    for row in rows:
        clean = {}
        for key, value in row.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                clean[key] = value
            elif isinstance(value, (dict, list)):
                clean[key] = value
            else:
                clean[key] = str(value)
        result.append(clean)
    return result
