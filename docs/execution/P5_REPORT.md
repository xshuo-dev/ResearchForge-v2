# P5 — Web / cloud control plane (stage report)

Phase: P5 (21 tasks). Repository: `E:\ResearchForge`, branch `v6`.
Scope note: pre-production only. No cloud resource was purchased, nothing was
deployed to a server, no production data was touched, and no paid model key was
used.

## 1. Commits

| Commit | Contents |
| --- | --- |
| `96c5365` | `feat(cloud): postgres control plane with auth, tenants, devices, sync and gateway (P5-01..P5-07, P5-10..P5-16)` |
| this commit | P5-08/09/17/18/19/20/21: outbound connector, console, security hardening, latency probe, backup, live e2e, gate report |

## 2. Tasks

| Task | Status | Evidence |
| --- | --- | --- |
| P5-01 cloud ADR + threat model | PASS | `docs/adr/0008-cloud-architecture.md` |
| P5-02 FastAPI skeleton | PASS | `apps/api/main.py` boots from env only (33 routes); fails closed without `RF_DATABASE_URL` |
| P5-03 PostgreSQL migrations / tenants / pool | PASS | `runtime/cloud/db.py`, `migrations/0001,0002`; `tests/cloud/test_migrations.py` 6 passed |
| P5-04 auth, sessions, cookies | PASS | `tests/cloud/test_auth.py` 12 passed |
| P5-05 workspace policy | PASS | `tests/cloud/test_tenants.py` 6 passed |
| P5-06 device pairing | PASS | `tests/cloud/test_devices.py` 8 passed |
| P5-07 device revocation | PASS | same file (revoke → 403 on offers) |
| P5-08 outbound WSS connector | PASS (deviation) | `runtime/cloud/deskconn.py`, `tests/cloud/test_transport.py` 5 passed |
| P5-09 web console | PASS | `packages/workbench-ui/src/cloud/CloudConsole.tsx`, `apps/web/dist`, `tests/cloud/test_web_console.py` 4 passed |
| P5-10 task offer protocol | PASS | `tests/cloud/test_sync.py` 10 passed |
| P5-11 seq replay / ack / redaction | PASS | same file; `test_live_e2e.py` |
| P5-12 selective sync | PASS | upload requires `selected: true` |
| P5-13 object storage policy | PASS | 415/413/403 matrix in `test_sync.py` |
| P5-14 model gateway / rate limit / BYOK | PASS (library level) | `tests/cloud/test_gateway.py` 9 passed |
| P5-15 budget reservation | PASS (library level) | 402 on over-reservation, settle idempotent 409 |
| P5-16 network failure tests | PASS | reconnect backoff, `Retry-After` on 429, clock-skew refusal |
| P5-17 CSP/CORS/CSRF/SSRF | PASS | `tests/cloud/test_security.py` 12 passed |
| P5-18 latency probe | PASS (local only) | `evidence/p5_load.json`, `scripts/p5_load_probe.py` |
| P5-19 secrets / backup / restore | PASS | `runtime/cloud/backup.py`, `test_security.py` backup cases |
| P5-20 multi-user web→desktop e2e | PASS | `tests/cloud/test_live_e2e.py` |
| P5-21 gate + deployment checklist | PASS | `docs/execution/P5-21-predeployment-checklist.md`, this report |

## 3. Modules built

- `runtime/cloud/`: `settings.py`, `db.py` + `migrations/0001_identity.sql`,
  `0002_sync_and_usage.sql`, `security.py`, `store.py`, `auth.py`, `tenants.py`,
  `devices.py`, `sync.py`, `gateway.py`, `ws.py`, `deskconn.py`, `backup.py`,
  `app.py`, `pg.py`.
- `apps/api/main.py` — ASGI entrypoint (env-only configuration).
- `packages/workbench-ui/src/cloud/CloudConsole.tsx` + `apps/web/src/cloud.ts` —
  browser console (login, workspaces, device approve/revoke, budget).
- `scripts/p5_load_probe.py` — reproducible latency probe.
- Tests: `tests/cloud/{conftest,test_health,test_auth,test_tenants,test_devices,test_sync,test_gateway,test_migrations,test_transport,test_security,test_web_console,test_live_e2e}.py`.

## 4. Commands and exit codes (all real)

```text
python -m pytest -q                      → 381 passed, 5 skipped in 151.49s
python -m pytest tests/cloud -q          → 83 passed in 74.64s
tsc -p apps/web/tsconfig.json --noEmit   → exit 0
node apps/web/scripts/build.mjs          → build ok: dist/app.js 7 619 907 B, app.css 101 490 B
python scripts/p5_load_probe.py          → ok true, worst P95 64.03 ms
python -c "import apps.api.main"         → FastAPI, 33 routes (exit 0)
```

`pytest.ini` now includes `tests/cloud` in `testpaths`; before that the cloud suite
was invisible to a plain `pytest` run, which would have let a regression ship
silently.

## 5. Real defects found by the tests (17)

| # | Defect | Symptom |
| --- | --- | --- |
| 1 | `hash_password` format string had six `{}` for five values | `IndexError: Replacement index 5 out of range` |
| 2 | `identify` middleware skipped all `/v1/auth*` | `/v1/auth/session` always 401 |
| 3 | `login` raised inside the transaction that counted failures | lockout counter never advanced; 12 bad passwords all 401 |
| 4 | UUID columns compared to request strings | pairing completion and revoke always 404 |
| 5 | `TenantError` hard-coded 403 | unknown role/user reported as a permission error; unknown user hit the FK first and became a 500 |
| 6 | `Account.get` passed `params={}` | query string dropped → 422 on `GET /v1/devices?workspaceId=` |
| 7 | `exec_driver_sql` with `:named` params | `psycopg.errors.SyntaxError: syntax error at or near ":"` |
| 8 | 429 responses carried no `Retry-After` | clients could not back off |
| 9 | `db.rollback` silently did nothing with an empty ledger | "rolled back" without rolling anything back |
| 10 | `sync.approve` / `_describe_offer` compared UUIDs to strings | offers were never found (404) |
| 11 | `download_file` set headers on the injected response, then returned a new one | `x-rf-sha256` lost |
| 12 | `sync.download` returned a `UUID` as `fileId` | starlette `AttributeError: 'UUID' object has no attribute 'encode'` |
| 13 | `Sealer.open` let `InvalidTag` escape | 500 instead of a controlled `SecurityError` |
| 14 | WS handler called `ack(seq=…)` with the wrong keyword, swallowed by a bare `except` | connection closed with no error frame |
| 15 | connector backoff multiplied jitter outside the cap | 30.223 s > 30 s cap |
| 16 | `/v1/auth/session` did not return the account email the console typed | console could not show who is signed in |
| 17 | console/e2e clients reused keep-alive sockets | `WinError 10054` under load; fixed with `Connection: close` |

## 6. Evidence

| Artifact | Fact |
| --- | --- |
| `evidence/p5_load.json` | `{"ok": true, "worstP95Ms": 64.03}`; health P95 19.05 ms, session 30.36 ms, devices 64.03 ms, usage 60.88 ms; 196–495 req/s at concurrency 8; `notACloudMeasurement: true` |
| `tests/cloud/test_live_e2e.py` | owner + member in one workspace; member offers work over HTTP; a real WebSocket client signs the hello, receives the offer, stores two events (`api_key` redacted), acks 2; owner decides the offer; upload/download round trip matches sha256; acked events are not replayed |
| `tests/cloud/test_security.py` | security headers on success *and* error responses; CSRF required on unsafe methods; origin allow-list; `HttpOnly`/`SameSite` cookies; sealed backups (wrong key and tampered tail fail closed; restore into an emptied database works) |
| PostgreSQL | real 16.2 (`x86_64-pc-mingw64`) started by `runtime/cloud/pg.py`, one database per test |

## 7. Cost / token ledger

| Phase | Requests | Input | Cached | Output |
| --- | --- | --- | --- | --- |
| P4 ended at | 2 075 | 440.55 M | 438.16 M | 1.30 M |
| P5 ended at | 2 348 | 481.93 M | 479.27 M | 1.46 M |
| **P5 delta** | **273** | **41.38 M** | **41.11 M** | **0.16 M** |

Model spend on the product itself during P5: **0** (no paid upstream call; the
gateway was exercised at reservation/ledger level only).

## 8. Not proven (honest bounds)

1. No cloud instance exists: every latency number is a workstation baseline.
2. The model gateway never proxied a live paid model; token accounting is proven at
   insert/reserve/settle level, not against a provider receipt.
3. The desktop connector is Python (sidecar), not a Rust task — documented deviation.
4. Single-process assumption: no horizontal scale test, no shared pub/sub.
5. SSRF coverage for the cloud app is "it performs no outbound requests"; the
   existing outbound guard belongs to the P2 MCP transport.
6. No penetration test or external security review.
7. Backup/restore was proven on the test database size, not on a multi-GB dataset.

## 9. Risks carried into P6

- R1: billing phase (P6) will touch money-adjacent state; it must stay sandbox-only.
- R2: the 2 vCPU / 2 GiB target is still unmeasured on real hardware.
- R3: single-process WebSocket fan-out caps concurrency.
- R4: `RF_MASTER_KEY` loss makes BYOK material and backups unrecoverable — operator
  procedure needed.

## 10. Next phase

P6 — membership, billing and operator console (18 tasks), sandbox payments only, no
real charge, no production deployment.
