"""RC11.7 SQLite thread-safety tests for the AgentRunner harness.

These exercise the real SQLite store: background agent threads write events while
the main thread shuts down and closes the connection. The fix must stop any
background thread from executing against a closed connection (which crashed the
process with a Windows access violation) and keep the database integral.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from runtime.harness import agent_runner
from runtime.sidecar.store import Store


class _WriteAdapter:
    """Adapter that records events from its own turn and from a lingering thread."""

    def __init__(self, config, recorder, task_id):
        self.recorder = recorder
        self.task_id = task_id
        self.closed = False
        self._stop = threading.Event()

    def build(self):
        self.recorder.record("runtime.log", {"message": "adapter built"})

    def run_prompt(self, prompt):
        # The turn itself writes, then starts a background writer that outlives it,
        # mimicking a watchdog/cancel thread that is still emitting events.
        self.recorder.record("task.input", {"text": prompt})
        ticker = threading.Thread(
            target=self._linger_writes, name=f"linger-{self.task_id}", daemon=True
        )
        ticker.start()
        time.sleep(0.2)
        return None

    def _linger_writes(self):
        n = 0
        while not self._stop.is_set() and n < 400:
            self.recorder.record("runtime.log", {"message": f"linger {n}"})
            n += 1
            time.sleep(0.005)

    def is_waiting_for_confirmation(self):
        return False

    def interrupt(self):
        self._stop.set()

    def close(self):
        self.closed = True
        self._stop.set()


class _IdleAdapter:
    def __init__(self, config, recorder, task_id):
        self.recorder = recorder
        self.closed = False

    def build(self):
        self.recorder.record("runtime.log", {"message": "idle built"})

    def run_prompt(self, prompt):
        time.sleep(0.05)

    def is_waiting_for_confirmation(self):
        return False

    def interrupt(self):
        pass

    def close(self):
        self.closed = True


class _Provider:
    name = "test"
    base_url = "http://127.0.0.1:1"
    model = "test-model"

    def require_key(self):
        return "test-key"


def _runner(store: Store, adapter_factory) -> agent_runner.AgentRunner:
    return agent_runner.AgentRunner(store, provider_factory=_Provider, adapter_factory=adapter_factory)


def _project(store: Store, scratch: Path) -> dict:
    root = scratch / "proj"
    root.mkdir(parents=True, exist_ok=True)
    return store.add_project("thread-safety", str(root))


def test_shutdown_then_close_does_not_crash_or_lose_data(scratch):
    """A lingering background writer must not touch a closed connection."""
    store = Store(scratch / "db")
    runner = _runner(store, _WriteAdapter)
    project = _project(store, scratch)
    try:
        runner.start(project["project_id"], "t", "prompt", approval_mode="auto", timeout_seconds=1)
        # Let the turn and its lingering writer start.
        time.sleep(0.3)
        runner.shutdown("test shutdown")
        # Closing the store right after shutdown is what used to crash the process.
        store.close()
    except Exception as exc:  # pragma: no cover - a crash surfaces as a fatal abort, not here  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        pytest.fail(f"shutdown/close raised: {type(exc).__name__}: {exc}")

    # Reopen and confirm the database is integral and the real writes were kept.
    reopened = Store(scratch / "db")
    assert reopened.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    task = reopened.get_task(_only_task_id(reopened))
    assert task is not None
    reopened.close()


def test_multiple_agents_concurrent_writes_stay_integral(scratch):
    store = Store(scratch / "db")
    runner = _runner(store, _IdleAdapter)
    project = _project(store, scratch)
    task_ids: list[str] = []
    try:
        for i in range(5):
            started = runner.start(
                project["project_id"], f"t{i}", "prompt", approval_mode="auto", timeout_seconds=5
            )
            task_ids.append(started["taskId"])
        # Multiple threads writing events to several tasks concurrently.
        writers: list[threading.Thread] = []

        def _write_loop(tid: str) -> None:
            for k in range(20):
                store.append_events(
                    [{"task_id": tid, "run_id": "r", "type": "runtime.log", "payload": {"k": k}}]
                )

        for tid in task_ids:
            writers.append(threading.Thread(target=_write_loop, args=(tid,), daemon=True))
        for w in writers:
            w.start()
        for w in writers:
            w.join(timeout=15)
        runner.shutdown("done")
    finally:
        store.close()
    reopened = Store(scratch / "db")
    assert reopened.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    reopened.close()


def test_late_write_after_closed_is_dropped(scratch):
    """A recorder whose runner is closed drops late writes instead of erroring."""
    store = Store(scratch / "db")
    runner = _runner(store, _IdleAdapter)
    project = _project(store, scratch)
    runner.start(project["project_id"], "t", "prompt", approval_mode="auto", timeout_seconds=5)
    task_id = _only_task_id(store)
    runner.shutdown("closed")
    recorder = agent_runner.StoreRecorder(store, task_id, "r", closed=runner._closed)
    runner._closed.set()
    # A background thread writing after close must be a safe no-op, not a crash.
    assert recorder._append([{"task_id": task_id, "run_id": "r", "type": "runtime.log", "payload": {}}]) == 0
    store.close()


def _only_task_id(store: Store) -> str:
    row = store.conn.execute("SELECT task_id FROM tasks ORDER BY created_at LIMIT 1").fetchone()
    return str(row["task_id"])
