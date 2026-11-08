# P5-21 — Pre-production deployment checklist

Scope: a single 2 vCPU / 2 GiB Linux instance running the control plane, plus the
static console. Nothing here authorises a production launch; it lists what must be
true before one, and what is still unproven.

## 1. Build and test gates

| Check | Command | Expected |
| --- | --- | --- |
| Backend + all other suites | `python -m pytest -q` | 381 passed, 5 skipped |
| Cloud surface only | `python -m pytest tests/cloud -q` | 83 passed |
| Console typecheck | `node_modules/.bin/tsc -p apps/web/tsconfig.json --noEmit` | exit 0 |
| Console bundle | `node apps/web/scripts/build.mjs` | `dist/app.js` ≈ 7.6 MB |
| Latency baseline | `python scripts/p5_load_probe.py` | `ok: true`, worst P95 ≤ 250 ms locally |

## 2. Environment (the process refuses to start without these)

```text
RF_ENVIRONMENT=production          # forces debug=false, docs off, secure cookies
RF_DATABASE_URL=postgresql+psycopg://USER:PASS@HOST:5432/rf
RF_MASTER_KEY=<base64 of ≥32 random bytes>   # generate once, store in a secret manager
RF_ALLOWED_ORIGINS=https://console.example.com
RF_COOKIE_SECURE=true
RF_DATA_DIR=/var/lib/researchforge
RF_OBJECT_STORE_DIR=/var/lib/researchforge/objects
```

`Settings.validate()` rejects: debug in production, `cookie_secure=false`, a
wildcard origin, a missing or short master key, and a missing database URL.

## 3. Database

1. `CREATE DATABASE rf;` — the app never creates databases.
2. `python -m runtime.cloud.db migrate` (or `migrate(url)`) applies `0001`, `0002`;
   the `schema_migrations` ledger records filename + checksum.
3. Health of the deployment is `GET /readyz`, which reads `pg_tables` rather than
   trusting a cached flag.
4. Rollback path: `rollback(conn, steps=1)` reverses the last migration; it raises
   instead of silently doing nothing when there is nothing to roll back.

## 4. Reverse proxy / TLS

- Terminate TLS at nginx/Caddy; forward `Host`, `X-Forwarded-Proto`.
- Only `/` (static console) and `/v1/*` + `/v1/devices/ws` need to be exposed.
- `/docs`, `/redoc`, `/openapi.json` are disabled when `RF_ENVIRONMENT=production`.
- WebSocket upgrade must be enabled on the `/v1/devices/ws` location.

## 5. Secrets

- Master key lives in the platform secret store, never in a unit file or image.
- Device private keys never leave the desktop; the server only stores public keys
  and fingerprints.
- BYOK keys are sealed with AES-GCM under the master key before insert.
- Backups: `backup.dump(url, path, master_key=...)` produces a sealed blob; a wrong
  key or a corrupted tail fails closed. Restore with `backup.restore(...)` into an
  empty database, then re-run `/readyz`.

## 6. Capacity and limits

- Default per-session rate limit 120 req/min; login lockout after 10 failures/15 min.
- Upload ceiling 50 MiB, body ceiling 1 MiB, content-type allow-list enforced.
- Event payloads redacted (`api_key`, `token`, `password`, `secret`,
  `authorization`) and truncated at 4000 characters before storage.
- Local baseline (workstation, concurrency 8, 240 req/endpoint): P50 14–33 ms,
  P95 19–64 ms, 196–495 req/s. **Not a cloud measurement** — re-run on the rented
  instance before promising any capacity.

## 7. Observability

- Structured request logs go to stdout; the access log is enough at this size.
- Audit rows: every state change writes to `audit`/`schema_migrations`/`model_usage`
  so a post-mortem can reconstruct who did what.
- Alerting thresholds to set: `/readyz` non-200, login-lockout spike, 5xx rate,
  `ReservedMicroUsd` left non-zero for longer than a request lifetime.

## 8. Still unproven before a launch

1. No real cloud instance has been provisioned; every number above is local.
2. Model gateway was proven at reservation/ledger level, not against a live paid
   upstream — no paid key exists in this phase.
3. The desktop connector runs in the Python sidecar, not in a Rust task (see ADR 0008).
4. Multi-instance scaling is out of scope; the WebSocket fan-out assumes one process.
5. No penetration test, no external security review, no load test against real
   network latency.
