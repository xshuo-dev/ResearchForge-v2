# Task C — cloud resource acceptance preparation (2 vCPU / 2 GB)

Scope: **local or isolated test environment only.** No production server was contacted, nothing was
purchased, nothing was deployed anywhere.

## 1. What the deployment kit contains

| file | purpose |
| --- | --- |
| `deploy/README.md` | capacity budget, install steps, verification, rollback, monitoring thresholds |
| `deploy/postgres/tuning-2c2g.conf` | PostgreSQL 16 memory caps for a 2 GB host |
| `deploy/postgres/pg_hba.minimal.conf` | loopback-only, `scram-sha-256`, everything else rejected |
| `deploy/systemd/researchforge-api.service` | API unit: `MemoryHigh=384M`, `MemoryMax=512M`, hardening |
| `deploy/systemd/researchforge-backup.service|.timer` | verified dump every six hours |
| `deploy/scripts/limits.env` | worker/concurrency/request limits, no secrets |
| `deploy/scripts/healthcheck.sh` | `/healthz`, `/readyz`, table count, optional direct `psql` probe |
| `deploy/scripts/backup.sh` | `pg_dump -Fc`, verify with `pg_restore --list`, sha256, rotate `KEEP_DAYS` |
| `deploy/scripts/restore.sh` | restore into a **new** database, verify table count and `schema_migrations` |
| `deploy/scripts/rollback.sh` | restore, then rename live → `_pre_<stamp>` and restored → live |
| `deploy/scripts/monitor.sh` | one JSON line per run, non-zero exit on threshold breach |

## 2. Memory budget (measured by parsing the committed files)

The gate parses the tuning file and the unit instead of trusting prose:

| item | value |
| --- | --- |
| API `MemoryMax` (hard cap) | 512 MB |
| PostgreSQL `shared_buffers` | 128 MB |
| `max_connections` × `work_mem` | 20 × 4 MB = 80 MB |
| `maintenance_work_mem` | 32 MB |
| **worst case** | **752 MB of 2 048 MB** (1 296 MB headroom) |

Measured resident memory of the real API on this machine (supervisor + worker, whole process tree of
`uvicorn apps.api.main:app --workers 1 --limit-concurrency 20`): **80.8 MB**, i.e. 16 % of the cap.
`measuredOnThisMachine.notACloudMeasurement` is `true` in the evidence file: this is a development
workstation, not a 2 vCPU / 2 GB host.

## 3. What was actually executed

`scripts/p7_deploy_gate.py` → `evidence/p7_deploy.json` (`{"ok": true}`, 19 checks):

1. **Real PostgreSQL 16** started through `runtime/cloud/pg.py`, migrations applied.
2. **Real uvicorn** started in `RF_ENV=production` with the cookie/CSRF/origin settings from the kit,
   `--workers 1 --limit-concurrency 20 --no-server-header`. The strict `Settings.validate()` passed,
   which is what production mode enforces.
3. `healthcheck.sh` → **exit 0**, `healthy: tables=29`.
4. `backup.sh` → **exit 0**, 61 704-byte custom-format dump, `tables_with_data=29`, sha256 written.
5. `restore.sh <dump>` → **exit 0**, `restore ok: db=…_restore tables=29 migrations=6`.
6. `rollback.sh <dump>` → **exit 0**, `previous=…_pre_<stamp>`, i.e. the swap and the kept-aside
   database both happened.
7. `monitor.sh` → **exit 0**, one JSON line
   `{"ts":…,"api_ok":true,"db_ok":true,"db_size_mb":8,"disk_free_gb":129.5,"backup_age_hours":0,"status":0,"notes":[]}`.
8. Static checks: every script parses under bash, the API has a memory cap, PostgreSQL listens only on
   `127.0.0.1`, `max_connections` stays ≤ 40, and no committed file contains key material.

`tests/test_deploy_kit.py` — **7 passed**: required files exist, unit caps memory and never runs as
root, loopback-only database, no secrets in the kit, every script parses, scripts refuse to run without
their inputs, and rollback refuses while the API is answering.

## 4. Defects found while building this kit

1. `healthcheck.sh` originally looked for `"status":"ok"` and `"database":"ok"`, but the real payloads are
   `{"ok":true,…}` from `/healthz` and `{"ok":true,"tables":[…]}` from `/readyz` — the check would have
   reported unhealthy on a healthy server. Fixed to the real contract.
2. The same script assumed `/readyz` returns a *number* of tables; it returns the **list of names**. The
   check now counts the array entries, so `tables=29` is real.
3. `monitor.sh` used `pgrep`, which does not exist in every bash on Windows, and its JSON assembly
   produced an empty `""` entry for an empty notes list. Both fixed (guarded `pgrep`, explicit join).
4. The gate measured only the `uvicorn` supervisor (4.3 MB) and would have under-reported memory by 19×;
   it now sums the whole process tree (80.8 MB), because an under-estimate is the dangerous direction.
5. `backup.sh`/`restore.sh` were invoked without arguments by the first gate version, so
   `${1:?usage: …}` fired — a reminder that a script which refuses to run is working as designed.

## 5. Still BLOCKED

| item | why | what would unblock it |
| --- | --- | --- |
| The kit runs on a 2 vCPU / 2 GB Ubuntu 22.04 host | no such host is available and deploying one is not authorised | owner provides an isolated test host; then run the seven commands in `deploy/README.md` and attach `evidence/p7_deploy.json` |
| TLS termination, reverse proxy, public hostname | depends on the owner's hosting decision; nothing is exposed in this phase | owner names the domain and the terminator (nginx/Caddy/load balancer) |

## HUMAN REVIEW REQUIRED

- Whether the control plane should be internet-facing at all before a pilot, or reachable only over a VPN.
- Retention of dumps (`KEEP_DAYS=7`) versus the owner's data-retention policy.
- `BACKUP_GPG_RECIPIENT` is unset by default: backups are plain dumps with `0600` on the host. Encrypting
  them is an operational decision that needs a key custodian (see task E).
