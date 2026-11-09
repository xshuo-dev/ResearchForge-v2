# ResearchForge cloud control plane — minimal deployment for a 2 vCPU / 2 GB Ubuntu host

Scope: **local or isolated test environment only.** Nothing here may be pointed at a production
server without the owner's written authorisation. Real payments stay disabled.

## What runs on the server, and what does not

| component | on the server? | why |
| --- | --- | --- |
| `apps/api` (FastAPI control plane) | yes | accounts, devices, sync relay, billing ledger, market |
| PostgreSQL 16 | yes | the only durable store on the server |
| Desktop workbench (`ResearchForge.exe`) | **no** | it is a per-user desktop app; research runs execute on the user's machine |
| OpenHands agents, LangGraph research pipeline, thesis export | **no** | heavy CPU/RAM work stays on the desktop; the server never runs user code |
| Model inference | **no** | the server only meters usage; inference is performed by the desktop with the user's key |

That split is what makes 2 vCPU / 2 GB enough: the server keeps connections and rows, not compute.

## Capacity budget (2 vCPU / 2 GB)

| item | cap | where it is set |
| --- | --- | --- |
| API process RSS | soft 384 MiB, hard 512 MiB | `systemd/researchforge-api.service` (`MemoryHigh`, `MemoryMax`) |
| API workers | 1 | `scripts/limits.env` (`UVICORN_WORKERS=1`) |
| API concurrent requests | 20 | `UVICORN_LIMIT_CONCURRENCY=20` |
| API request body | 1 MiB | `RF_MAX_BODY_BYTES=1048576` |
| PostgreSQL `shared_buffers` | 128 MiB | `postgres/tuning-2c2g.conf` |
| PostgreSQL `work_mem` | 4 MiB | same |
| PostgreSQL `max_connections` | 20 | same |
| PostgreSQL `maintenance_work_mem` | 32 MiB | same |
| PostgreSQL `effective_cache_size` | 384 MiB | same |
| backups on disk | 7 dumps, then rotate | `scripts/backup.sh` (`KEEP_DAYS=7`) |

Worst case resident: 512 (API) + 128 (shared buffers) + ~200 (postgres backends, OS, journald) ≈ **840 MiB**
of 2 048 MiB, leaving room for the page cache and for `apt` during upgrades.

## Install (Ubuntu 22.04/24.04, as root or with sudo)

```bash
# 1. packages
apt-get update && apt-get install -y python3.12 python3.12-venv postgresql-16 postgresql-client-16 curl

# 2. unprivileged service account
useradd --system --home /opt/researchforge --shell /usr/sbin/nologin researchforge

# 3. code + venv
install -d -o researchforge -g researchforge /opt/researchforge /var/lib/researchforge /var/backups/researchforge
rsync -a --exclude .venv --exclude node_modules --exclude .work ./ /opt/researchforge/
cd /opt/researchforge && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.lock.txt

# 4. PostgreSQL
install -m 0644 deploy/postgres/tuning-2c2g.conf /etc/postgresql/16/main/conf.d/10-researchforge.conf
install -m 0640 -o postgres -g postgres deploy/postgres/pg_hba.minimal.conf /etc/postgresql/16/main/pg_hba.conf.edit  # review, then replace
systemctl reload postgresql

# 5. secrets (never committed: generated on the host)
install -d -m 0700 -o researchforge -g researchforge /etc/researchforge
printf 'RF_MASTER_KEY=%s\n' "$(/opt/researchforge/.venv/bin/python -c \
  'from runtime.cloud.settings import generate_master_key; print(generate_master_key())')" \
  > /etc/researchforge/secrets.env
chown researchforge:researchforge /etc/researchforge/secrets.env && chmod 0600 /etc/researchforge/secrets.env

# 6. database + migrations
sudo -u postgres createuser --pwprompt researchforge          # set a random password
sudo -u postgres createdb --owner researchforge researchforge
RF_DATABASE_URL='postgresql+psycopg://researchforge:<password>@127.0.0.1:5432/researchforge' \
  .venv/bin/python -m runtime.cloud.db migrate

# 7. service + timers
install -m 0644 deploy/systemd/researchforge-api.service /etc/systemd/system/
install -m 0644 deploy/systemd/researchforge-backup.service deploy/systemd/researchforge-backup.timer /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now researchforge-api researchforge-backup.timer
```

## Verify (the same commands the gate runs locally)

```bash
deploy/scripts/healthcheck.sh          # /healthz, /readyz and a real table count; exit 0 = healthy
deploy/scripts/monitor.sh              # one JSON line: health, rows, db size, disk, memory, backup age
deploy/scripts/backup.sh               # dump + verify + rotate
deploy/scripts/restore.sh <dump>       # restore into a fresh database and print the table count
deploy/scripts/rollback.sh <dump>      # swap the live database for the restored one
```

## Rollback

Two layers:

1. **Code**: `systemctl stop researchforge-api`, reinstall the previous release directory, `systemctl start`.
   The database is not touched, so a code-only rollback needs no data step.
2. **Data**: `deploy/scripts/rollback.sh <dump>` restores the dump into a new database, verifies the table
   count, then renames the live database to `researchforge_pre_<timestamp>` and the restored one to
   `researchforge`. The renamed old database stays on disk for inspection; drop it manually after the
   incident review.

Never edit a migration in place on a host: `runtime/cloud/db.py` records a checksum per file and refuses
to continue when the recorded checksum no longer matches.

## Monitoring

`scripts/monitor.sh` is designed for a 15-minute systemd timer or cron entry. It emits one JSON line per
run and exits non-zero when any threshold is crossed, so `OnFailure=` in a timer unit (or cron mail) is
the alerting channel. Deliberately no external metrics service: no account, no network egress, no cost.

| signal | warn | fail |
| --- | --- | --- |
| `/healthz` `/readyz` | — | non-200 or `db` not `ok` |
| API RSS | > 400 MiB | > 480 MiB |
| disk free on `/var` | < 2 GiB | < 512 MiB |
| newest backup age | > 36 h | > 72 h |
| database size | > 1 GiB | > 1.5 GiB |

## What this plan does **not** claim

- It was **not** executed on a 2 vCPU / 2 GB Ubuntu host: no such host is available to this project, so
  `evidence/p7_deploy.json` records `notACloudMeasurement: true` and a BLOCKED item for the real host.
- Ubuntu package names, `pg_hba` details and `systemd` unit syntax are written for 22.04/24.04 but were
  verified only by static checks and by running the scripts against a local PostgreSQL 16 — not by
  installing on the target image.
- No TLS termination, no reverse proxy, no domain name: those depend on the owner's hosting decision and
  are listed as open items in `docs/execution/P7-C-deployment.md`.
- Backups are encrypted only if `BACKUP_GPG_RECIPIENT` is set; by default they are plain dumps with
  `0600` permissions on a host you control.
