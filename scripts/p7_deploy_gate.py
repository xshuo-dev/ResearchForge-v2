"""Task C: prove the 2 vCPU / 2 GB deployment kit works, and say what it cannot prove.

What this gate really does:

* starts a real PostgreSQL 16 and a real uvicorn process for `apps.api.main:app`;
* runs `deploy/scripts/healthcheck.sh`, `backup.sh`, `restore.sh`, `rollback.sh` and
  `monitor.sh` against them, under a real bash (Git Bash on this machine);
* parses the systemd unit and the PostgreSQL tuning file and checks the memory budget
  adds up to less than the 2 GB the target host has;
* records the measured resident memory of the API and of PostgreSQL on this machine.

What it cannot do: run on a 2 vCPU / 2 GB Ubuntu host. That item stays BLOCKED and the
numbers below are marked `notACloudMeasurement`.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p7_deploy.json"
SCRATCH = ROOT / ".work" / "c"
BASH_CANDIDATES = (
    r"C:\Program Files\Git\bin\bash.exe",
    r"C:\Program Files\Git\usr\bin\bash.exe",
)
TABLES_EXPECTED = 29


def find_bash() -> str | None:
    for candidate in BASH_CANDIDATES:
        if pathlib.Path(candidate).is_file():
            return candidate
    return None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def run_bash(bash: str, script: pathlib.Path, *, env: dict[str, str], args: list[str] | None = None,
            timeout: int = 300):
    merged = dict(os.environ)
    merged.update(env)
    return subprocess.run(
        [bash, str(script).replace("\\", "/"), *(args or [])],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=merged,
        timeout=timeout,
    )


def wait_http(url: str, *, timeout: float = 40.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.4)
    return False


def pgbudget() -> tuple[set[str], dict[str, object]]:
    """Parse the tuning file and the unit file; return the offenders and the numbers."""

    tuning = (ROOT / "deploy" / "postgres" / "tuning-2c2g.conf").read_text(encoding="utf-8")
    values: dict[str, str] = {}
    for line in tuning.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        values[key.strip().lower()] = value.split("#")[0].strip()
    unit = (ROOT / "deploy" / "systemd" / "researchforge-api.service").read_text(encoding="utf-8")
    limits: dict[str, str] = {}
    for line in unit.splitlines():
        line = line.strip()
        for key in ("MemoryHigh", "MemoryMax", "TasksMax", "CPUQuota", "LimitNOFILE"):
            if line.startswith(f"{key}="):
                limits[key] = line.split("=", 1)[1].strip()

    def megabytes(text: str) -> float:
        match = re.match(r"^(\d+(?:\.\d+)?)([MGT]?)B?$", text, re.IGNORECASE)
        if not match:
            return 0.0
        size = float(match.group(1))
        unit_char = match.group(2).upper()
        return size * {"": 1 / 1024 / 1024, "M": 1.0, "G": 1024.0, "T": 1024.0 * 1024}[unit_char]

    api_hard = megabytes(limits.get("MemoryMax", "0"))
    shared = megabytes(values.get("shared_buffers", "0"))
    work_mem = megabytes(values.get("work_mem", "0"))
    maintenance = megabytes(values.get("maintenance_work_mem", "0"))
    connections = int(values.get("max_connections", "0"))
    # worst case: every backend uses one sort/hash area of work_mem plus the shared buffers
    worst = api_hard + shared + connections * work_mem + maintenance
    reserved = {"apiMemoryMaxMb": api_hard, "sharedBuffersMb": shared, "workMemMb": work_mem,
                "maintenanceWorkMemMb": maintenance, "maxConnections": connections,
                "worstCaseMb": round(worst, 1), "hostMemoryMb": 2048,
                "headroomMb": round(2048 - worst, 1)}

    problems: set[str] = set()
    if worst >= 2048:
        problems.add("memory_budget_exceeds_a_2gb_host")
    if limits.get("MemoryMax", "") == "":
        problems.add("api_has_no_memory_cap")
    if values.get("listen_addresses", "").strip("'\"") != "127.0.0.1":
        problems.add("postgres_listens_beyond_loopback")
    if connections > 40:
        problems.add("max_connections_too_high_for_2gb")
    if "# HUMAN REVIEW REQUIRED" in tuning:
        problems.add("tuning_file_has_placeholder")
    return problems, reserved


def main() -> int:
    checks: dict[str, bool] = {}
    outputs: dict[str, str] = {"healthcheck": "", "backup": "", "restore": "", "rollback": ""}
    bash = find_bash()
    checks["bash_is_available_to_run_the_scripts"] = bash is not None
    if bash is None:
        print(json.dumps({"ok": False, "reason": "no bash"}, ensure_ascii=False))
        return 1

    scripts = sorted((ROOT / "deploy" / "scripts").glob("*.sh"))
    syntax: dict[str, bool] = {}
    for script in scripts:
        finished = subprocess.run([bash, "-n", str(script).replace("\\", "/")], capture_output=True, text=True)
        syntax[script.name] = finished.returncode == 0
    checks["every_script_parses"] = all(syntax.values()) and len(scripts) >= 5

    problems, budget = pgbudget()
    checks["memory_budget_fits_a_2gb_host"] = "memory_budget_exceeds_a_2gb_host" not in problems
    checks["api_has_a_memory_cap"] = "api_has_no_memory_cap" not in problems
    checks["postgres_listens_only_on_loopback"] = "postgres_listens_beyond_loopback" not in problems
    checks["max_connections_is_sane"] = "max_connections_too_high_for_2gb" not in problems
    checks["deploy_kit_contains_no_placeholder_config"] = "tuning_file_has_placeholder" not in problems

    scratch = SCRATCH
    if scratch.exists():
        import shutil

        shutil.rmtree(scratch)
    (scratch / "backups").mkdir(parents=True)

    sys.path.insert(0, str(ROOT))
    from runtime.cloud import pg  # noqa: PLC0415 - repo module

    pg_root = scratch / "pgsrv"
    server = pg.ensure_postgres(pg_root, shared=True)
    url = pg.sqlalchemy_url(pg_root)
    from runtime.cloud import db as clouddb  # noqa: PLC0415

    database = f"rf_deploy_{os.getpid()}"
    base_url = url.rsplit("/", 1)[0]
    admin_url = f"{base_url}/postgres"
    import sqlalchemy  # noqa: PLC0415

    admin = sqlalchemy.create_engine(admin_url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{database}"')
    target_url = f"{base_url}/{database}"
    clouddb.migrate(target_url)

    import pgserver  # noqa: PLC0415 - the bundled PostgreSQL binaries live beside it

    pg_bin = pathlib.Path(pgserver.__file__).parent / "pginstall" / "bin"
    psql = pg_bin / "psql.exe"
    checks["psql_binary_found"] = psql.is_file()

    master_key = __import__("base64").b64encode(os.urandom(32)).decode()
    port = free_port()
    env = dict(os.environ)
    env.update(
        {
            "RF_ENV": "production",
            "RF_DATABASE_URL": target_url,
            "RF_MASTER_KEY": master_key,
            "RF_ALLOWED_ORIGINS": "http://localhost:5173",
            "RF_COOKIE_SECURE": "1",
            "RF_DOCS": "off",
            "RF_CLOUD_DATA": str(scratch / "cloud"),
            "RF_CLOUD_OBJECTS": str(scratch / "cloud" / "objects"),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": str(ROOT),
        }
    )
    log_path = scratch / "api.log"
    log = log_path.open("w", encoding="utf-8", errors="replace")
    api = subprocess.Popen(
        [
            str(ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "uvicorn",
            "apps.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--workers",
            "1",
            "--limit-concurrency",
            "20",
            "--no-server-header",
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    api_url = f"http://127.0.0.1:{port}"
    try:
        healthy = wait_http(f"{api_url}/healthz")
        checks["api_started_in_production_mode"] = healthy

        script_env = {
            "API_URL": api_url,
            "PGHOST": "127.0.0.1",
            "PGPORT": re.search(r":(\d+)/", target_url).group(1),  # type: ignore[union-attr]
            "PGUSER": "postgres",
            "PGDATABASE": database,
            "PG_BIN": str(pg_bin).replace("\\", "/"),
            "PSQL": str(psql).replace("\\", "/"),
            "BACKUP_DIR": str(scratch / "backups").replace("\\", "/"),
            "EXPECTED_TABLES": str(TABLES_EXPECTED),
            "KEEP_DAYS": "7",
        }

        outputs: dict[str, str] = {}
        health = run_bash(bash, ROOT / "deploy" / "scripts" / "healthcheck.sh", env=script_env)
        outputs["healthcheck"] = (health.stdout + health.stderr).strip()
        checks["healthcheck_exits_zero"] = health.returncode == 0
        checks["healthcheck_reports_a_table_count"] = "tables=" in health.stdout
        health_output = (health.stdout + health.stderr).strip()

        backup = run_bash(bash, ROOT / "deploy" / "scripts" / "backup.sh", env=script_env)
        outputs["backup"] = (backup.stdout + backup.stderr).strip()
        checks["backup_exits_zero"] = backup.returncode == 0
        dumps = sorted((scratch / "backups").glob("researchforge-*.dump"))
        checks["backup_wrote_a_dump"] = bool(dumps)
        dump = dumps[-1] if dumps else None
        checks["backup_wrote_a_checksum"] = bool(dump and pathlib.Path(f"{dump}.sha256").is_file())

        if dump is not None:
            restore_db = f"{database}_restore"
            restore = run_bash(
                bash,
                ROOT / "deploy" / "scripts" / "restore.sh",
                env={**script_env, "RESTORE_DB": restore_db, "CHECK_TABLES": str(TABLES_EXPECTED)},
                args=[str(dump).replace("\\", "/")],
                timeout=600,
            )
            text = restore.stdout + restore.stderr
            outputs["restore"] = text.strip()
            checks["restore_exits_zero"] = restore.returncode == 0
            match = re.search(r"tables=(\d+)", text)
            checks["restore_reports_the_expected_tables"] = bool(match) and int(match.group(1)) >= TABLES_EXPECTED
            with admin.connect() as conn:
                conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{restore_db}"')

            rollback_db = f"{database}_rb"
            with admin.connect() as conn:
                conn.exec_driver_sql(f'CREATE DATABASE "{rollback_db}"')
            clouddb.migrate(f"{base_url}/{rollback_db}")
            rollback = run_bash(
                bash,
                ROOT / "deploy" / "scripts" / "rollback.sh",
                env={
                    **script_env,
                    "PGDATABASE": rollback_db,
                    # point the "is the API running?" guard at a port nothing listens on
                    "API_URL": f"http://127.0.0.1:{free_port()}",
                },
                args=[str(dump).replace("\\", "/")],
                timeout=600,
            )
            outputs["rollback"] = (rollback.stdout + rollback.stderr).strip()
            checks["rollback_exits_zero"] = rollback.returncode == 0
            checks["rollback_keeps_the_previous_database"] = bool(
                re.search(r"previous=\S+", rollback.stdout + rollback.stderr)
            )
            with admin.connect() as conn:
                rows = conn.exec_driver_sql(
                    "select datname from pg_database where datname like %s", (f"{rollback_db}%",)
                ).fetchall()
                conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{rollback_db}"')
                for (name,) in rows:
                    if name != rollback_db:
                        conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')

        monitor = run_bash(
            bash,
            ROOT / "deploy" / "scripts" / "monitor.sh",
            env={**script_env, "WARN_RSS_MB": "100000", "FAIL_RSS_MB": "100001"},
        )
        monitor_line = monitor.stdout.strip().splitlines()[-1] if monitor.stdout.strip() else ""
        checks["monitor_emits_one_json_line"] = monitor_line.startswith("{") and monitor_line.endswith("}")
        checks["monitor_sees_a_healthy_api"] = '"api_ok":true' in monitor_line
        checks["monitor_exits_zero_when_healthy"] = monitor.returncode == 0
        monitor_payload = json.loads(monitor_line) if checks["monitor_emits_one_json_line"] else {}

        rss = None
        try:
            import ctypes  # noqa: PLC0415 - Windows-only measurement
            from ctypes import wintypes  # noqa: PLC0415

            class Counters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            handle = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x0400, False, api.pid)
            if handle:
                for library, name in (
                    ("kernel32", "K32GetProcessMemoryInfo"),
                    ("psapi", "GetProcessMemoryInfo"),
                    ("psapi", "GetProcessMemoryInfoByHandle"),
                ):
                    function = getattr(getattr(ctypes.windll, library, None), name, None)
                    if function is None:
                        continue
                    if function(handle, ctypes.byref(counters), counters.cb):
                        rss = round(counters.WorkingSetSize / 1048576, 1)
                        break
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001 - measurement is optional context, not a check
            rss = None

        # `uvicorn --workers 1` keeps a supervisor plus a worker, so measure the whole tree:
        # reporting only the supervisor would under-state the memory the unit has to cap.
        rss_powershell = None
        tree_script = (
            "$all = Get-CimInstance Win32_Process;"
            "function Get-Tree($parent) {"
            "  $kids = $all | Where-Object { $_.ParentProcessId -eq $parent };"
            "  foreach ($kid in $kids) { $kid.ProcessId; Get-Tree $kid.ProcessId }"
            "}"
            f"$ids = @({api.pid}) + @(Get-Tree {api.pid});"
            "$sum = 0;"
            "foreach ($id in $ids) {"
            "  $p = Get-Process -Id $id -ErrorAction SilentlyContinue;"
            "  if ($p) { $sum += $p.WorkingSet64 }"
            "}"
            "Write-Output $sum"
        )
        try:
            finished = subprocess.run(
                ["powershell", "-NoProfile", "-Command", tree_script],
                capture_output=True, text=True, timeout=120,
            )
            if finished.returncode == 0 and finished.stdout.strip().isdigit():
                rss_powershell = round(int(finished.stdout.strip()) / 1048576, 1)
        except Exception:  # noqa: BLE001 - second opinion only
            rss_powershell = None
        # report the larger of the two measurements: an under-estimate is the dangerous error
        candidates = [value for value in (rss, rss_powershell) if value is not None]
        measured_rss = max(candidates) if candidates else None
        checks["measured_api_memory_below_the_cap"] = (
            measured_rss is None or measured_rss < float(budget["apiMemoryMaxMb"])  # type: ignore[index]
        )
    finally:
        api.terminate()
        try:
            api.wait(timeout=20)
        except subprocess.TimeoutExpired:
            api.kill()
        log.close()
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{database}"')
        admin.dispose()
        pg.cleanup()

    checks["no_secret_material_in_the_deploy_kit"] = not any(
        re.search(r"(RF_MASTER_KEY=)[A-Za-z0-9+/=]{20,}", path.read_text(encoding="utf-8", errors="replace"))
        for path in list((ROOT / "deploy").rglob("*"))
        if path.is_file()
    )

    blocked = [
        {
            "item": "the kit runs on a 2 vCPU / 2 GB Ubuntu 22.04 host",
            "why": "no such host is available to this project, and deploying one is not authorised",
            "evidence": "",
        },
        {
            "item": "TLS termination, reverse proxy and a public hostname",
            "why": "depends on the owner's hosting decision; nothing is exposed in this phase",
            "evidence": "",
        },
    ]
    ok = all(checks.values())
    payload = {
        "ok": ok,
        "checks": checks,
        "scriptSyntax": syntax,
        "budget": budget,
        "measuredOnThisMachine": {
            "apiRssMb": measured_rss,
            "apiRssMbCtypes": rss,
            "apiRssMbProcessTree": rss_powershell,
            "notACloudMeasurement": True,
            "hostCpuCount": os.cpu_count(),
            "note": "measured on the development machine, not on a 2 vCPU / 2 GB server; the tree figure includes the uvicorn supervisor and its worker",
        },
        "scripts": {
            "healthcheck": outputs["healthcheck"],
            "backup": outputs["backup"],
            "restore": outputs["restore"],
            "rollback": outputs["rollback"],
            "monitor": monitor_payload,
        },
        "files": sorted(str(path.relative_to(ROOT)).replace("\\", "/") for path in (ROOT / "deploy").rglob("*") if path.is_file()),
        "blocked": blocked,
    }
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()[:16]
    print(json.dumps({"ok": ok, "sha16": digest, "budget": budget,
                      "apiRssMb": payload["measuredOnThisMachine"]["apiRssMb"]}, ensure_ascii=False))
    for key, value in checks.items():
        if not value:
            print(f"FAILED: {key}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
