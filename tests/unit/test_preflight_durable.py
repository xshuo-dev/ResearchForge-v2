"""Tests for the read-only durable preflight (RC11.1-B).

The preflight must detect every class of historical data that would break or
defeat the v23 immutability rules, must never write to the database it scans,
and must be schema-aware so it behaves on a genuine v22 database (which has no
durable structures yet) as well as on one that already carries them.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from runtime.ops.preflight import (  # noqa: E402
    DurablePreflight,
    PrelightError,
    preflight_database,
)
from runtime.sidecar.store import SCHEMA_VERSION, Store  # noqa: E402

TRIGGERS = (
    "events_no_update",
    "events_no_delete",
    "tool_invocations_no_delete",
    "tool_invocations_no_reclassify",
    "external_effects_no_delete",
    "external_effects_no_reclassify",
)


def _drop_guards(conn: sqlite3.Connection) -> None:
    for name in TRIGGERS:
        conn.execute("DROP TRIGGER IF EXISTS " + name)


@pytest.fixture()
def v22(scratch: pathlib.Path) -> pathlib.Path:
    """A genuine mainline v22 database, with no durable structures."""
    db = scratch / "v22.db"
    store = Store(db)
    project = store.add_project("P", str(db) + "/root")
    store.conn.execute(
        "INSERT INTO tasks (task_id, project_id, title, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("t1", project["project_id"], "w", "ok", "now", "now"),
    )
    store.conn.commit()
    store.migrate(to=22)
    store.close()
    return db


@pytest.fixture()
def v23(scratch: pathlib.Path) -> pathlib.Path:
    """A consistent v23 database carrying durable structures."""
    db = scratch / "v23.db"
    store = Store(db)
    project = store.add_project("P", str(db) + "/root")
    store.conn.execute(
        "INSERT INTO tasks (task_id, project_id, title, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("t1", project["project_id"], "w", "ok", "now", "now"),
    )
    digest = hashlib.sha256(b"{}").hexdigest()
    chain_hash = Store.event_content_hash(
        event_id="eid-1", task_id="t1", run_id="r1", seq=1, at="now",
        event_type="state", payload_json="{}", raw_event_type=None, prev_hash="",
    )
    store.conn.execute(
        "INSERT INTO events (task_id, run_id, seq, at, type, payload, raw_event_type,"
        " event_id, prev_hash, content_hash)"
        " VALUES ('t1','r1',1,'now','state','{}',NULL,'eid-1','',?)", (chain_hash,)
    )
    store.conn.execute(
        "INSERT INTO tool_invocations (invocation_id, task_id, run_id, attempt, tool_name,"
        " args_hash, status, result_hash, created_at, updated_at, idempotent)"
        " VALUES ('inv-1','t1','r1',1,'ls','a','succeeded','r','now','now',0)"
    )
    store.conn.execute(
        "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key,"
        " provider, status, evidence, created_at, updated_at, reconciled_at)"
        " VALUES ('eff-1','t1','inv-1','k','x','committed','ev','now','now','now')"
    )
    store.conn.execute(
        "INSERT INTO task_checkpoints (checkpoint_id, task_id, run_id, attempt, version,"
        " event_seq, durable_state, payload, sha256, created_at, valid, event_id, event_hash)"
        " VALUES ('ck-1','t1','r1',1,1,1,'RUNNING','{}','%s','now',1,'eid-1','%s')"
        % (digest, chain_hash)
    )
    store.conn.commit()
    store.close()
    return db


def _checks(report: dict) -> set[str]:
    return {f["check"] for f in report["findings"]}


def test_clean_v22_is_clean(v22):
    report = preflight_database(v22)
    assert report["clean"] is True, report["findings"]


def test_clean_v23_is_clean(v23):
    report = preflight_database(v23)
    assert report["clean"] is True, report["findings"]


def test_missing_database_raises(scratch: pathlib.Path):
    with pytest.raises(PrelightError):
        preflight_database(scratch / "absent.db")


def test_preflight_is_read_only(v23):
    """Scanning must not create, update or delete anything, nor migrate."""
    before = pathlib.Path(v23).read_bytes()
    before_conn = sqlite3.connect(f"file:{v23}?mode=ro", uri=True)
    before_rows = {
        r[0]: r[1]
        for r in before_conn.execute(
            "SELECT name, (SELECT COUNT(*) FROM pragma_table_info(name)) "
            "FROM sqlite_master WHERE type='table'"
        )
    }
    before_conn.close()

    report = preflight_database(v23)
    assert report["clean"] is True

    assert pathlib.Path(v23).read_bytes() == before
    after_conn = sqlite3.connect(f"file:{v23}?mode=ro", uri=True)
    after_rows = {
        r[0]: r[1]
        for r in after_conn.execute(
            "SELECT name, (SELECT COUNT(*) FROM pragma_table_info(name)) "
            "FROM sqlite_master WHERE type='table'"
        )
    }
    after_conn.close()
    assert after_rows == before_rows


def test_duplicate_task_seq_detected(v22):
    conn = sqlite3.connect(v22)
    conn.execute("INSERT INTO events (task_id, run_id, seq, at, type, payload)"
                 " VALUES ('t1','r1',1,'now','state','{}')")
    conn.execute("INSERT INTO events (task_id, run_id, seq, at, type, payload)"
                 " VALUES ('t1','r2',1,'now','state','{}')")
    conn.commit()
    conn.close()
    report = preflight_database(v22)
    assert "duplicate_task_seq" in _checks(report)


def test_illegal_event_seq_detected(v22):
    conn = sqlite3.connect(v22)
    conn.execute("INSERT INTO events (task_id, run_id, seq, at, type, payload)"
                 " VALUES ('t1','r1',0,'now','state','{}')")
    conn.commit()
    conn.close()
    assert "illegal_event_seq" in _checks(preflight_database(v22))


def test_event_seq_gap_detected(v22):
    conn = sqlite3.connect(v22)
    for seq in (1, 2, 5):
        conn.execute("INSERT INTO events (task_id, run_id, seq, at, type, payload)"
                     " VALUES ('t1','r1',?,'now','state','{}')", (seq,))
    conn.commit()
    conn.close()
    assert "event_seq_gap" in _checks(preflight_database(v22))


def test_empty_event_id_detected(v23):
    conn = sqlite3.connect(v23)
    _drop_guards(conn)
    conn.execute(
        "INSERT INTO events (task_id, run_id, seq, at, type, payload, raw_event_type,"
        " event_id, prev_hash, content_hash)"
        " VALUES ('t1','r1',2,'now','state','{}',NULL,'','ph','hh')"
    )
    conn.commit()
    conn.close()
    assert "empty_event_id" in _checks(preflight_database(v23))


def test_event_hash_mismatch_detected(v23):
    conn = sqlite3.connect(v23)
    _drop_guards(conn)
    conn.execute("UPDATE events SET content_hash='tampered' WHERE task_id='t1' AND seq=1")
    conn.commit()
    conn.close()
    assert "event_hash_mismatch" in _checks(preflight_database(v23))


def test_checkpoint_unknown_task_detected(v23):
    conn = sqlite3.connect(v23)
    digest = hashlib.sha256(b"{}").hexdigest()
    conn.execute(
        "INSERT INTO task_checkpoints (checkpoint_id, task_id, run_id, attempt, version,"
        " event_seq, durable_state, payload, sha256, created_at, valid, event_id, event_hash)"
        " VALUES ('ck-g','ghost','r1',1,2,1,'RUNNING','{}','%s','now',1,'e','h')" % digest
    )
    conn.commit()
    conn.close()
    assert "checkpoint_unknown_task" in _checks(preflight_database(v23))


def test_checkpoint_broken_event_seq_detected(v23):
    conn = sqlite3.connect(v23)
    digest = hashlib.sha256(b"{}").hexdigest()
    conn.execute(
        "INSERT INTO task_checkpoints (checkpoint_id, task_id, run_id, attempt, version,"
        " event_seq, durable_state, payload, sha256, created_at, valid, event_id, event_hash)"
        " VALUES ('ck-b','t1','r1',1,2,999,'RUNNING','{}','%s','now',1,'e','h')" % digest
    )
    conn.commit()
    conn.close()
    assert "checkpoint_broken_event_seq" in _checks(preflight_database(v23))


def test_checkpoint_digest_mismatch_detected(v23):
    conn = sqlite3.connect(v23)
    conn.execute("UPDATE task_checkpoints SET sha256='bad' WHERE checkpoint_id='ck-1'")
    conn.commit()
    conn.close()
    assert "checkpoint_digest_mismatch" in _checks(preflight_database(v23))


def test_effect_invalid_status_detected(v23):
    conn = sqlite3.connect(v23)
    conn.execute(
        "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key,"
        " provider, status, evidence, created_at, updated_at, reconciled_at)"
        " VALUES ('eff-x','t1','inv-1','k2','x','weird','ev','now','now','now')"
    )
    conn.commit()
    conn.close()
    assert "effect_invalid_status" in _checks(preflight_database(v23))


def test_effect_unknown_without_evidence_detected(v23):
    conn = sqlite3.connect(v23)
    conn.execute(
        "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key,"
        " provider, status, evidence, created_at, updated_at, reconciled_at)"
        " VALUES ('eff-u','t1','inv-1','k3','x','unknown','','now','now',NULL)"
    )
    conn.commit()
    conn.close()
    assert "effect_unknown_without_evidence" in _checks(preflight_database(v23))


def test_effect_dangling_invocation_detected(v23):
    conn = sqlite3.connect(v23)
    conn.execute(
        "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key,"
        " provider, status, evidence, created_at, updated_at, reconciled_at)"
        " VALUES ('eff-d','t1','nope','k4','x','committed','ev','now','now','now')"
    )
    conn.commit()
    conn.close()
    assert "effect_dangling_invocation" in _checks(preflight_database(v23))


def test_effect_resolved_without_reconciliation_time_detected(v23):
    conn = sqlite3.connect(v23)
    conn.execute(
        "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key,"
        " provider, status, evidence, created_at, updated_at, reconciled_at)"
        " VALUES ('eff-t','t1','inv-1','k5','x','committed','ev','now','now',NULL)"
    )
    conn.commit()
    conn.close()
    assert "effect_resolved_without_reconciliation_time" in _checks(preflight_database(v23))


def test_snapshot_records_objects_and_digest(v23, scratch: pathlib.Path):
    scanner = DurablePreflight(v23)
    snap = scanner.snapshot()
    assert snap["schema_version"] == SCHEMA_VERSION
    assert snap["sha256"] == hashlib.sha256(pathlib.Path(v23).read_bytes()).hexdigest()
    assert "task_checkpoints" in snap["tables"]
    assert "events_no_update" in snap["triggers"]
    assert snap["durable_tables_present"] == [
        "task_checkpoints", "tool_invocations", "external_effects", "event_heads",
    ] or set(snap["durable_tables_present"]).issubset(
        {"task_checkpoints", "tool_invocations", "external_effects", "event_heads"}
    )

    out = scratch / "snap.json"
    written = scanner.snapshot_to(out)
    assert json.loads(out.read_text(encoding="utf-8"))["database"] == str(v23)
    assert written["database"] == str(v23)
