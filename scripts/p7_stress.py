"""P7-13: measure what the product actually costs on this machine.

Three real measurements, no simulation:

* sidecar cold start and steady-state memory for the desktop runtime;
* event throughput and database growth (the write path a long research task hammers);
* cloud API latency under concurrency (the same probe P5-18 used).

Every number is written to ``evidence/p7_stress.json`` with the hardware it was taken
on, so nobody mistakes a laptop for the 2C2G target.
"""

from __future__ import annotations

import json
import os
import pathlib
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "evidence" / "p7_stress.json"
EVENTS = 4000


def free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def rss_mb(pid: int) -> float:
    import psutil

    try:
        return psutil.Process(pid).memory_info().rss / (1024 * 1024)
    except Exception:  # noqa: BLE001 - the process may exit between samples
        return 0.0


def sidecar_facts() -> dict:
    import psutil

    root = Path(tempfile.mkdtemp(prefix="p7-stress-", dir=str(REPO / ".work")))
    state = root / "state"
    projects = root / "projects"
    state.mkdir(parents=True, exist_ok=True)
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    port = free_port()
    env = dict(os.environ)
    env.update(
        {
            "PYTHONPATH": str(REPO),
            "PYTHONIOENCODING": "utf-8",
            "RF_SIDECAR_TOKEN": "t" * 40,
        }
    )
    started = time.perf_counter()
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "runtime.sidecar",
            "--state-dir",
            str(state),
            "--workspaces",
            str(state / "workspaces"),
            "--projects-root",
            str(projects),
            "--port",
            str(port),
        ],
        env=env,
        cwd=str(REPO),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    line = process.stdout.readline()
    if not line.strip().startswith("{"):
        detail = ""
        if process.stderr is not None:
            detail = process.stderr.read()[-400:]
        raise SystemExit(f"sidecar did not start: {line!r} stderr={detail!r}")
    cold_start = time.perf_counter() - started

    def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            method=method,
            data=payload,
            headers={"X-RF-Token": "t" * 40, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    try:
        idle = rss_mb(process.pid)
        status, project = call("POST", "/v1/projects", {"name": "stress"})
        assert status == 200, project
        project_id = project["project"]["project_id"]

        # a real command run: measure the peak memory of the sidecar while it supervises
        peak = idle
        done = threading.Event()

        def sample() -> None:
            nonlocal peak
            while not done.is_set():
                peak = max(peak, rss_mb(process.pid))
                time.sleep(0.1)

        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        status, run = call(
            "POST",
            "/v1/runs",
            {"projectId": project_id, "argv": ["python", "-c", "print(sum(range(200000)))"], "approvalMode": "auto"},
        )
        assert status == 200, run
        task_id = run["taskId"]
        deadline = time.time() + 120
        state_name = "unknown"
        while time.time() < deadline:
            status, task = call("GET", f"/v1/tasks/{task_id}")
            state_name = task["task"]["state"]
            if state_name in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.25)
        done.set()
        sampler.join(timeout=5)

        database = state / "researchforge.db"

        def footprint() -> int:
            total = 0
            for name in ("", "-wal", "-shm"):
                path = pathlib.Path(str(database) + name)
                if path.exists():
                    total += path.stat().st_size
            return total

        from runtime.sidecar.store import Store

        store = Store(database)
        bytes_before = footprint()
        started_events = time.perf_counter()
        batch: list[dict] = []

        def flush() -> None:
            if batch:
                store.append_events(list(batch))
                batch.clear()

        for index in range(EVENTS):
            batch.append(
                {
                    "task_id": task_id,
                    "run_id": "run_stress",
                    "type": "stress.fill",
                    "payload": {"i": index, "note": "payload " * 4},
                    "raw_event_type": "ActionEvent",
                }
            )
            if len(batch) >= 100:
                flush()
        flush()
        store.conn.commit()
        write_seconds = time.perf_counter() - started_events

        read_started = time.perf_counter()
        rows = store.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        read_seconds = time.perf_counter() - read_started
        store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        bytes_after = footprint()
        store.close()

        return {
            "coldStartSeconds": round(cold_start, 2),
            "idleRssMb": round(idle, 1),
            "peakRssMb": round(peak, 1),
            "commandState": state_name,
            "eventsWritten": EVENTS,
            "writeSeconds": round(write_seconds, 3),
            "eventsPerSecond": int(EVENTS / write_seconds) if write_seconds else None,
            "dbGrowthBytes": bytes_after - bytes_before,
            "bytesPerEvent": round((bytes_after - bytes_before) / EVENTS, 1),
            "readSeconds": round(read_seconds, 3),
            "historyRows": rows,
        }
    finally:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()


def cloud_facts() -> dict:
    """Run the P5 load probe again; it already knows how to stand a server up."""

    script = REPO / "scripts" / "p5_load_probe.py"
    if not script.is_file():
        return {"skipped": "p5_load_probe.py is missing"}
    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    payload = REPO / "evidence" / "p5_load.json"
    if payload.is_file():
        data = json.loads(payload.read_text(encoding="utf-8"))
        return {"rerun": True, "worstP95Ms": data.get("worstP95Ms"), "endpoints": data.get("endpoints")}
    return {"rerun": False, "exit": completed.returncode, "stderr": (completed.stderr or "")[-400:]}


def main() -> int:
    import psutil

    facts = {
        "machine": {
            "platform": platform.platform(),
            "cpuCount": os.cpu_count(),
            "totalRamGb": round(psutil.virtual_memory().total / (1024**3), 1),
            "python": platform.python_version(),
        },
        "sidecar": sidecar_facts(),
        "cloud": cloud_facts(),
        "notACloudMeasurement": True,
        "note": "measured on this laptop, not on the 2C2G target host",
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "sidecar": facts["sidecar"], "cloud": facts["cloud"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
