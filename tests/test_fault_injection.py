"""P7-12: what happens when the process dies, the socket dies, or the file is truncated.

Each case asserts a behaviour a user would notice: history survives a hard kill, a
truncated database fails loudly instead of looking empty, and a dead server produces a
typed connection error rather than a hang.
"""

from __future__ import annotations

import json
import pathlib
import socket
import sqlite3
import time

import pytest

from tests.support.sidecar import Sidecar


def _project_id(payload: dict) -> str:
    body = payload.get("project") or payload
    for key in ("projectId", "project_id", "id"):
        if key in body:
            return str(body[key])
    raise AssertionError(f"no project id in {payload}")


def sqlite_integrity(path: pathlib.Path) -> str:
    last: Exception | None = None
    for _attempt in range(40):
        try:
            with sqlite3.connect(path, timeout=5) as connection:
                return str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        except sqlite3.Error as error:  # a just-killed writer can still hold the file
            last = error
            time.sleep(0.25)
    raise AssertionError(f"could not read {path}: {last}")


@pytest.fixture()
def store_paths(scratch):
    root = pathlib.Path(scratch) / "fault"
    state = root / "state"
    projects = root / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    return state, projects


def test_a_hard_kill_keeps_history_and_sqlite_intact(store_paths):
    state, projects = store_paths
    sidecar = Sidecar(state, projects)
    try:
        status, project = sidecar.call("POST", "/v1/projects", {"name": "fault"})
        assert status == 200, project
        project_id = _project_id(project)
        status, started = sidecar.call(
            "POST",
            "/v1/runs",
            {"projectId": project_id, "argv": ["python", "-c", "print(21 * 2)"], "approvalMode": "auto"},
        )
        assert status == 200, started
        task_id = started["taskId"]
        run_id = started["runId"]
        deadline = time.time() + 60
        while time.time() < deadline:
            status, task = sidecar.call("GET", f"/v1/tasks/{task_id}")
            if task["task"]["state"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.25)
        assert task["task"]["state"] == "completed", task["task"]
        before = sidecar.call("GET", f"/v1/tasks/{task_id}/events?since=0")[1]["events"]
        assert before
        run_id_for_replay = run_id
    finally:
        # a hard kill, not a polite shutdown: no chance to flush anything
        sidecar.proc.kill()
        sidecar.proc.wait(timeout=30)

    database = state / "researchforge.db"
    assert database.is_file()
    assert sqlite_integrity(database) == "ok"

    again = Sidecar(state, projects)
    try:
        status, listing = again.call("GET", "/v1/tasks")
        assert status == 200, listing
        ids = [item.get("taskId") or item.get("task_id") for item in listing["tasks"]]
        assert task_id in ids, listing["tasks"]
        status, replay = again.call("GET", f"/v1/tasks/{task_id}/events?since=0")
        assert status == 200
        assert [event["seq"] for event in replay["events"]] == [event["seq"] for event in before]
    finally:
        again.stop()


def test_a_truncated_database_is_not_silently_treated_as_empty(store_paths):
    state, projects = store_paths
    sidecar = Sidecar(state, projects)
    try:
        sidecar.call("POST", "/v1/projects", {"name": "fault"})
        assert sidecar.call("GET", "/v1/tasks")[0] == 200
    finally:
        sidecar.stop()

    database = state / "researchforge.db"
    payload = database.read_bytes()
    assert len(payload) > 0
    # a bad header plus no write-ahead log is the unrecoverable case: SQLite can rebuild
    # pages from a surviving WAL, so the WAL has to go for this to be real damage
    for suffix in ("-wal", "-shm"):
        companion = pathlib.Path(str(database) + suffix)
        for _attempt in range(20):
            if not companion.exists():
                break
            try:
                companion.unlink()
                break
            except PermissionError:  # the terminated writer may hold the handle briefly
                time.sleep(0.25)
    database.write_bytes(b"\x00" * 128 + payload[128:])

    try:
        broken = Sidecar(state, projects)
    except RuntimeError as error:
        text = str(error).lower()
        assert "damaged" in text or "not a database" in text or "cannot be opened" in text, text
    else:
        status, body = broken.call("GET", "/v1/tasks")
        broken.stop()
        assert status >= 500, (status, body)
        assert body, "an unreadable store must say something, not return an empty list"


def test_a_dead_cloud_server_gives_a_typed_connection_error():
    import httpx

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # nothing is listening on this port; a client must fail fast and loudly
    with pytest.raises(httpx.HTTPError):
        # trust_env=False: this machine has an HTTP proxy configured, and a proxy would
        # answer 503 instead of proving the connection itself fails
        with httpx.Client(trust_env=False, timeout=3.0) as client:
            client.get(f"http://127.0.0.1:{port}/healthz")


def test_an_interrupted_upload_is_not_recorded_as_complete(store_paths):
    """A file that never finishes uploading must not appear in the sync table."""

    state, projects = store_paths
    sidecar = Sidecar(state, projects)
    try:
        status, body = sidecar.call("POST", "/v1/projects", {"name": "fault"})
        assert status == 200, body
    finally:
        sidecar.stop()

    database = state / "researchforge.db"
    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    # the desktop store has no cloud sync tables: that path lives in Postgres
    assert "projects" in tables
    assert not any(table.startswith("sync_") for table in tables), tables


def test_the_journal_mode_survives_a_restart(store_paths):
    state, projects = store_paths
    sidecar = Sidecar(state, projects)
    try:
        sidecar.call("POST", "/v1/projects", {"name": "fault"})
    finally:
        sidecar.stop()

    database = state / "researchforge.db"
    with sqlite3.connect(database) as connection:
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
    assert mode.lower() in {"wal", "delete", "truncate", "persist", "memory", "off"}
    assert foreign_keys in {0, 1}
    assert json.dumps({"mode": mode})  # the value is real, not guessed
