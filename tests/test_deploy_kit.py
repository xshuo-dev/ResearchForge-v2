"""Task C: the 2 vCPU / 2 GB deployment kit must stay internally consistent.

These checks are cheap and run everywhere: they do not start PostgreSQL or uvicorn (the
gate `scripts/p7_deploy_gate.py` does that against a real database). What is asserted here
is the part that silently rots — a memory cap removed from the unit, a wildcard bind, a
secret pasted into a committed file, or a script that stops parsing.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
SCRIPTS = sorted((DEPLOY / "scripts").glob("*.sh"))


def test_all_deployment_files_are_present():
    for relative in (
        "README.md",
        "postgres/tuning-2c2g.conf",
        "postgres/pg_hba.minimal.conf",
        "systemd/researchforge-api.service",
        "systemd/researchforge-backup.service",
        "systemd/researchforge-backup.timer",
        "scripts/healthcheck.sh",
        "scripts/backup.sh",
        "scripts/restore.sh",
        "scripts/rollback.sh",
        "scripts/monitor.sh",
        "scripts/limits.env",
    ):
        assert (DEPLOY / relative).is_file(), f"missing {relative}"


def test_the_unit_caps_memory_and_never_asks_for_root():
    unit = (DEPLOY / "systemd" / "researchforge-api.service").read_text(encoding="utf-8")
    assert "MemoryMax=512M" in unit
    assert "MemoryHigh=384M" in unit
    assert "User=researchforge" in unit, "the service must not run as root"
    assert "NoNewPrivileges=yes" in unit
    assert "ProtectSystem=strict" in unit


def test_the_database_listens_only_on_loopback():
    tuning = (DEPLOY / "postgres" / "tuning-2c2g.conf").read_text(encoding="utf-8")
    assert re.search(r"listen_addresses\s*=\s*'127\.0\.0\.1'", tuning)
    assert "max_connections = 20" in tuning
    assert "shared_buffers = 128MB" in tuning
    hba = (DEPLOY / "postgres" / "pg_hba.minimal.conf").read_text(encoding="utf-8")
    assert "0.0.0.0/0               reject" in hba
    assert "scram-sha-256" in hba


def test_the_committed_kit_carries_no_secret_material():
    pattern = re.compile(r"(RF_MASTER_KEY\s*=\s*)[A-Za-z0-9+/=]{16,}")
    for path in DEPLOY.rglob("*"):
        if not path.is_file() or path.suffix in {".png", ".jpg", ".dump", ".gpg"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        assert not pattern.search(text), f"{path} appears to contain a master key"
        assert "BEGIN PRIVATE KEY" not in text, f"{path} contains a private key"
        assert "BEGIN OPENSSH PRIVATE KEY" not in text, f"{path} contains a private key"


def test_every_script_parses_under_bash():
    # Prefer Git Bash: the bash on PATH is often the WSL launcher, which refuses Windows paths.
    git_bash = (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    )
    bash = next((candidate for candidate in git_bash if pathlib.Path(candidate).is_file()), None)
    if bash is None:
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            bash = found
    if bash is None:
        pytest.skip("no bash available to syntax-check the deployment scripts")
    assert len(SCRIPTS) >= 5
    for script in SCRIPTS:
        finished = subprocess.run([bash, "-n", str(script)], capture_output=True, text=True)
        assert finished.returncode == 0, f"{script.name}: {finished.stderr}"


def test_the_scripts_refuse_to_run_without_their_inputs():
    backup = (DEPLOY / "scripts" / "backup.sh").read_text(encoding="utf-8")
    restore = (DEPLOY / "scripts" / "restore.sh").read_text(encoding="utf-8")
    rollback = (DEPLOY / "scripts" / "rollback.sh").read_text(encoding="utf-8")
    assert ': "${PGDATABASE:?PGDATABASE is required}"' in backup
    assert 'dump="${1:?usage: restore.sh' in restore
    assert "ROLLBACK REFUSED" in rollback, "rollback must refuse while the API is running"
    assert "pg_terminate_backend" in rollback


def test_the_monitor_and_healthcheck_report_machine_readable_state():
    monitor = (DEPLOY / "scripts" / "monitor.sh").read_text(encoding="utf-8")
    health = (DEPLOY / "scripts" / "healthcheck.sh").read_text(encoding="utf-8")
    assert '"api_ok"' in monitor and '"status"' in monitor
    assert "/healthz" in health and "/readyz" in health
    assert "EXPECTED_TABLES" in health, "the health check must catch missing migrations"
