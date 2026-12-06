"""RC21.3 schema v33: upgrade path, idempotency, rollback and failure atomicity."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from runtime.sidecar import store as store_module
from runtime.sidecar.store import SCHEMA_VERSION, Store


def _seed_v24(store: Store) -> None:
    store.migrate(24)
    with store.conn:
        store.conn.execute(
            "INSERT INTO projects (project_id, name, root, archived, created_at, updated_at)"
            " VALUES ('prj_v24','Legacy','E:/legacy',0,'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"
        )
        store.conn.execute(
            "INSERT INTO thesis_projects (project_id, title, degree, created_at, updated_at)"
            " VALUES ('thx_v24','Legacy Thesis','postgraduate','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"
        )
        store.conn.execute(
            "INSERT INTO evidence_claims (claim_id, project_id, text, kind, confidence, created_at, created_by)"
            " VALUES ('clm_v24','prj_v24','A legacy claim survives the upgrade.','statement',0.5,'2026-01-01T00:00:00Z','legacy')"
        )
        store.conn.execute(
            "INSERT INTO evidence_sources (source_id, project_id, kind, title, authors, doi, url, year,"
            " doi_verification, doi_verified_at, doi_source, confidence, created_at, created_by, extensions)"
            " VALUES ('src_v24','prj_v24','pdf','Legacy Paper','[]','10.1000/legacy','',2020,"
            " 'unverified','','',0.0,'2026-01-01T00:00:00Z','legacy','{}')"
        )


def _counts(store: Store) -> dict[str, int]:
    return {
        table: int(store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        for table in ("projects", "thesis_projects", "evidence_claims", "evidence_sources")
    }


def test_upgrade_v24_to_v33_preserves_data(scratch: Path):
    store = Store(scratch / "db")
    try:
        _seed_v24(store)
        before = _counts(store)
        assert store.migrate() == SCHEMA_VERSION == 33
        assert _counts(store) == before

        users = {row["user_id"]: row["role"] for row in store.conn.execute("SELECT * FROM users")}
        assert users["local-owner"] == "admin"

        members = {
            (row["project_id"], row["user_id"], row["role"])
            for row in store.conn.execute("SELECT * FROM project_members")
        }
        assert ("prj_v24", "local-owner", "owner") in members
        assert ("thx_v24", "local-owner", "owner") in members
    finally:
        store.close()


def test_migration_is_idempotent(scratch: Path):
    store = Store(scratch / "db")
    try:
        _seed_v24(store)
        assert store.migrate() == 33
        assert store.migrate() == 33
        rows = store.conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=33"
        ).fetchone()[0]
        assert rows == 1
        assert _counts(store)["evidence_claims"] == 1
    finally:
        store.close()


def test_rollback_to_32_removes_only_v33_objects(scratch: Path):
    store = Store(scratch / "db")
    try:
        _seed_v24(store)
        store.migrate()
        assert store.migrate(32) == 32
        tables = {
            row[0]
            for row in store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert "users" not in tables
        assert "project_members" not in tables
        assert _counts(store)["evidence_claims"] == 1

        assert store.migrate() == 33
        assert _counts(store)["evidence_claims"] == 1
    finally:
        store.close()


def test_failed_migration_rolls_back_whole_version(scratch: Path, monkeypatch):
    store = Store(scratch / "db")
    try:
        _seed_v24(store)
        store.migrate(32)
        broken = dict(store_module.MIGRATIONS[33])
        broken["up"] = [
            "CREATE TABLE IF NOT EXISTS rbac_partial_probe (id INTEGER)",
            "THIS IS NOT VALID SQL",
        ]
        monkeypatch.setitem(store_module.MIGRATIONS, 33, broken)
        with pytest.raises(sqlite3.Error):
            store.migrate()
        assert store.schema_version == 32
        tables = {
            row[0]
            for row in store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert "rbac_partial_probe" not in tables
        assert _counts(store)["evidence_claims"] == 1
    finally:
        store.close()
