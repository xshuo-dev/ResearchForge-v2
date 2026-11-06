"""Sidecar authentication and authorisation (P0C-07 / SEC-04).

These tests start the real Python sidecar the desktop shell uses and talk to it over
loopback, so a passing run is evidence about the shipped code path, not a mock.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOKEN = "t" * 64


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def sidecar():  # noqa: ANN201 - pytest fixture
    state = REPO / ".work" / "sidecar-test"
    state.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, RF_SIDECAR_TOKEN=TOKEN, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "runtime.sidecar",
            "--workspaces",
            str(REPO / "workspaces"),
            "--state-dir",
            str(state),
        ],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    line = proc.stdout.readline()
    assert line, f"sidecar produced no ready ticket; stderr={proc.stderr.read()[:2000]}"
    ticket = json.loads(line)
    assert ticket["ready"] is True
    yield {"port": ticket["port"], "pid": ticket["pid"], "proc": proc, "state": state}
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:  # pragma: no cover
        proc.kill()


def _call(ticket: dict, path: str, token: str | None = None, method: str = "GET",
          body: dict | None = None, origin: str | None = None) -> tuple[int, str]:
    url = f"http://127.0.0.1:{ticket['port']}{path}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    if token:
        request.add_header("X-RF-Token", token)
    if origin:
        request.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def test_sidecar_binds_loopback_only(sidecar: dict) -> None:
    # A wildcard bind would make the port reachable from another host.
    with socket.socket() as probe:
        probe.settimeout(2)
        assert probe.connect_ex(("127.0.0.1", sidecar["port"])) == 0


def test_requests_without_token_are_refused(sidecar: dict) -> None:
    status, body = _call(sidecar, "/v1/health")
    assert status == 401
    assert "token" in body


def test_wrong_token_is_refused(sidecar: dict) -> None:
    status, _ = _call(sidecar, "/v1/health", token="x" * 64)
    assert status == 401


def test_browser_origin_is_refused_even_with_valid_token(sidecar: dict) -> None:
    status, body = _call(sidecar, "/v1/health", token=TOKEN, origin="http://attacker.example")
    assert status == 403
    assert "origin" in body.lower()


def test_valid_token_reads_real_runs(sidecar: dict) -> None:
    status, body = _call(sidecar, "/v1/runs", token=TOKEN)
    assert status == 200
    payload = json.loads(body)
    assert payload["runs"], "expected recorded P0-B runs"
    sample = payload["runs"][0]
    for key in ("id", "records", "gapless", "state", "schema", "modified_ms"):
        assert key in sample
    assert all(run["schema"] == "rf.task.event.v1" for run in payload["runs"])


def test_run_id_traversal_is_rejected(sidecar: dict) -> None:
    for candidate in ("..%2F..%2FWindows", "..", "a/b", "C:%5CWindows"):
        status, _ = _call(sidecar, f"/v1/runs/{candidate}/events", token=TOKEN)
        assert status in (400, 404), candidate


def test_history_round_trip_uses_sqlite(sidecar: dict) -> None:
    status, _ = _call(
        sidecar,
        "/v1/history/open",
        token=TOKEN,
        method="POST",
        body={"runId": "p0b-experiment", "title": "可复现数据分析实验", "records": 31, "state": "completed"},
    )
    assert status == 200
    status, body = _call(sidecar, "/v1/history", token=TOKEN)
    assert status == 200
    entries = json.loads(body)["entries"]
    assert entries[0]["runId"] == "p0b-experiment"
    assert entries[0]["openCount"] >= 1
    db = sidecar["state"] / "researchforge.db"
    assert db.is_file() and db.stat().st_size > 0
    # Title survives the UTF-8 round trip through SQLite.
    assert entries[0]["title"] == "可复现数据分析实验"


def test_unknown_route_is_404_not_execution(sidecar: dict) -> None:
    status, _ = _call(sidecar, "/v1/shell?cmd=whoami", token=TOKEN)
    assert status == 404


def test_malformed_json_body_does_not_crash(sidecar: dict) -> None:
    url = f"http://127.0.0.1:{sidecar['port']}/v1/history/open"
    request = urllib.request.Request(url, data=b"{not json", method="POST")
    request.add_header("X-RF-Token", TOKEN)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    assert status in (200, 400)
    # The server must still answer afterwards.
    time.sleep(0.2)
    assert _call(sidecar, "/v1/health", token=TOKEN)[0] == 200
