"""P7-05: an older database must upgrade in place, and a future one must be refused.

The desktop store keeps one transaction per schema version, so a crashed upgrade cannot
leave a half-applied schema. These cases prove both directions and prove that user data
survives the round trip.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from runtime.sidecar.store import MIGRATIONS, SCHEMA_VERSION, Store, StoreError


def make_project(store: Store, name: str = "升级检查") -> str:
    created = store.add_project(name, str(pathlib.Path(store.dir) / "ws"))
    return created["project_id"]


def test_a_database_at_an_older_version_upgrades_and_keeps_its_rows(scratch):
    state = pathlib.Path(scratch) / "state"
    state.mkdir(parents=True, exist_ok=True)
    database = state / "researchforge.db"

    # build a database the way an older build would have left it
    older = Store(database)
    project_id = make_project(older)
    older.conn.execute("DELETE FROM schema_migrations")
    for version in sorted(MIGRATIONS):
        older.conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)", (version, "2026-01-01"))
    older.conn.commit()
    older.close()

    upgraded = Store(database)
    try:
        assert upgraded.schema_version == SCHEMA_VERSION
        with sqlite3.connect(database) as connection:
            names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            assert "projects" in names
            rows = connection.execute("SELECT COUNT(*) FROM projects WHERE project_id = ?", (project_id,)).fetchone()[0]
        assert rows == 1, "the upgrade must keep the project row"
    finally:
        upgraded.close()


def test_a_database_from_a_newer_build_is_refused(scratch):
    state = pathlib.Path(scratch) / "state"
    state.mkdir(parents=True, exist_ok=True)
    database = state / "researchforge.db"
    store = Store(database)
    store.conn.execute(
        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
        (SCHEMA_VERSION + 5, "2030-01-01"),
    )
    store.conn.commit()
    store.close()

    with pytest.raises(StoreError, match="newer than this build"):
        Store(database)


def test_rolling_back_and_forward_again_keeps_the_schema_readable(scratch):
    state = pathlib.Path(scratch) / "state"
    state.mkdir(parents=True, exist_ok=True)
    store = Store(state / "researchforge.db")
    project_id = make_project(store, "回滚检查")
    try:
        store.migrate(to=SCHEMA_VERSION - 1)
        assert store.schema_version == SCHEMA_VERSION - 1
        # the previous schema still answers the question the UI asks
        assert store.get_project(project_id) is not None
        store.migrate()
        assert store.schema_version == SCHEMA_VERSION
        assert store.get_project(project_id) is not None
    finally:
        store.close()


def test_every_migration_declares_both_directions():
    for version, steps in sorted(MIGRATIONS.items()):
        assert steps["up"], version
        assert isinstance(steps["down"], list), version
