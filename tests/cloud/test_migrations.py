"""Migration runner: idempotence, ordering and rollback (P5-03)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from runtime.cloud import db as migrations


def test_migrate_is_idempotent(database_url, db):
    first = migrations.pending(database_url)
    assert first == []
    with db.read() as conn:
        applied = [row[0] for row in conn.execute(text("SELECT filename FROM schema_migrations ORDER BY filename"))]
    assert applied == sorted(
        path.name for path in sorted(migrations.MIGRATIONS_DIR.glob("*.sql"))
    ) or applied == [path.name for path in sorted(migrations.MIGRATIONS_DIR.glob("*.sql"))]
    assert applied[0].startswith("0001_")


def test_migrate_records_checksums(database_url, db):
    with db.read() as conn:
        checksums = [row[0] for row in conn.execute(text("SELECT checksum FROM schema_migrations"))]
    assert all(len(value) == 64 for value in checksums)


def test_apply_is_idempotent_inside_one_connection(database_url, db):
    with db.begin() as conn:
        before = conn.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one()
    with db.begin() as conn:
        migrations.apply(conn)
        after = conn.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one()
    assert before == after


def test_core_tables_exist(database_url, db):
    expected = {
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
    }
    with db.read() as conn:
        names = {row[0] for row in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))}
    missing = expected - names
    assert not missing, missing


def test_rollback_steps_remove_the_last_migration(database_url, db):
    with db.read() as conn:
        before = conn.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one()
    migrations.migrate(database_url, steps=-1)
    with db.read() as conn:
        after = conn.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one()
    assert after == before - 1


def test_rollback_refuses_when_nothing_is_applied(database_url, db):
    migrations.migrate(database_url, steps=-10)
    with db.read() as conn:
        remaining = conn.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one()
    assert remaining == 0
    with pytest.raises(migrations.MigrationError):
        migrations.migrate(database_url, steps=-1)
