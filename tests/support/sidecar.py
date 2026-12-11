"""Shared helpers for tests that drive a real sidecar process."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Sidecar:
    def __init__(self, state_dir: Path, projects_root: Path, extra_env: dict | None = None) -> None:
        self.state_dir = state_dir
        self.projects_root = projects_root
        self.port = _free_port()
        self.token = "t" * 40
        self.proc = None
        self.env = dict(os.environ)
        self.env.update(extra_env or {})
        self.start()

    def start(self) -> None:
        # the product wants a real workspaces root; the helper owns creating it
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / "workspaces").mkdir(parents=True, exist_ok=True)
        self.projects_root.mkdir(parents=True, exist_ok=True)
        env = dict(self.env)
        env["PYTHONPATH"] = str(REPO)
        env["PYTHONIOENCODING"] = "utf-8"
        env["RF_SIDECAR_TOKEN"] = self.token
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar",
                "--state-dir",
                str(self.state_dir),
                "--workspaces",
                str(self.state_dir / "workspaces"),
                "--projects-root",
                str(self.projects_root),
                "--port",
                str(self.port),
            ],
            env=env,
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        line = self.proc.stdout.readline() if self.proc.stdout else ""
        if not line.strip().startswith("{"):
            self.proc.kill()
            stderr = ""
            try:
                stderr = (self.proc.stderr.read() or "")[-2000:] if self.proc.stderr else ""
            except Exception:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                pass
            raise RuntimeError(f"sidecar did not start: {line!r} stderr={stderr!r}")

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def __enter__(self) -> "Sidecar":
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()

    def restart(self) -> None:
        self.stop()
        self.proc = None
        self.start()

    def stop(self) -> None:
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
