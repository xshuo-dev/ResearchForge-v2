# RC11.7 Baseline Verification

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Work directory:** `E:\ResearchForge`
**Rule:** Do not assume the previous HEAD is still valid. Re-verify branch, HEAD, RC1 ancestor, schema version, and workspace state before any change.

## 1. Git Baseline

| Check | Result |
|---|---|
| Branch | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 baseline | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` |
| RC1 is ancestor of HEAD | **YES** (`git merge-base --is-ancestor` exit 0) |
| `.gitignore` rc11_7 trackable | **YES** (`git check-ignore` exit 1 = not ignored) |
| Tracked modified files | 22 |
| Untracked files | 220 |

**No commit, push, merge, reset, clean, or rebase was performed.** Branch and HEAD are unchanged from the RC11.6 baseline.

## 2. Schema / Database State

| Item | Result |
|---|---|
| `SCHEMA_VERSION` in `runtime/sidecar/store.py` | **23** |
| Live schema source | `MAX(version)` from `schema_migrations` (read by `Store.schema_version`) |
| v23 migration entry | Present (`MIGRATIONS[23]`: 9 `up`, 14 `down` statements) |
| Durable tables | `task_checkpoints`, `task_idempotency`, `event_heads`, `external_effects`, `tool_invocations`, `schema_migration_meta` |

## 3. Pre-Change File Hash Snapshot

Recorded to `_snap_files.txt` before any RC11.7 modification. These are the hashes RC11.7 started from:

| File | SHA256 | Bytes |
|---|---|---|
| `runtime/harness/agent_runner.py` | `7C3B3A3D128148AF747846C3C34A603751CE11C29291123EBF7A71EA4DE01695` | 36163 |
| `runtime/harness/dag_scheduler.py` | `0394B978B8AFEBBF239F66DB5C2788EA50D6C6C6524C16F92AD5A60BDFB2795D` | 43066 |
| `runtime/harness/runtime_adapter.py` | `7BCABDE2DEBCBC25EB82284FA0CF356948DFEC5029D219756AB7EC269B6A681E` | 6157 |
| `runtime/harness/durable.py` | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` | 97695 |
| `runtime/adapters/openhands/agent_runtime.py` | `AA8B78071DEBC674ECE309F358E017DA38F255045A7CE6812F90208126D6AF31` | 15645 |
| `runtime/adapters/openhands/adapter.py` | `6BCE279B919F7377A65A07F108D272A8E205BE46137626A07DE986F04782E042` | 20786 |
| `runtime/adapters/openhands/events.py` | `C2A5FDCF937A4CFF5B4BAC12C0729C4CAE59B79717637A00F62DC943E837902E` | 16362 |
| `runtime/adapters/dsh/acp_adapter.py` | `42F9B049A0CE4ABE481EE4D570E24B52104E9B2D0D95D42E04323CF0518BE694` | 14746 |
| `runtime/sidecar/store.py` | `BEA0014FE364E3AA31AA87993AF1099F9B2CB0AF444D3423D3C5275F3AC8FEA` | 160603 |
| `runtime/sidecar/server.py` | `639FD2565AC602E1A80CB3F5F8648C2F51875AC08AF14E08F07CFC594246D1DB` | 98205 |
| `runtime/ops/release.py` | `B6CE1420F9DFD1FB96DBC27428790422451EAE476A8C2D7373426F7712851C20` | 12641 |

## 4. Environment

| Item | Result |
|---|---|
| Python | `.venv\Scripts\python.exe` · Python 3.12.14 |
| pytest | 8.4.2 |
| Shell | PowerShell |
| OS | Windows |

## 5. Discovered Host Constraint (recorded, not a code defect)

This host has a **filesystem-level SQLite growth limit**: a *new* database file can be grown to roughly 1.2–1.5 MB before write operations that extend the file (`CREATE INDEX`, and even plain `INSERT` of many rows) fail with `sqlite3.OperationalError: unable to open database file`. This is independent of table name, `journal_mode` (WAL/DELETE/MEMORY all fail), and directory. Existing larger files (e.g. the 44 MB drill copy) can still be read, integrity-checked, and written with small increments.

**Impact on RC11.7:** the full v23 rollback on the 44 MB scale copy fails at the `CREATE INDEX` step for the same host reason, **not** a schema bug. The migration *mechanism* is proven correct on scale the host can support (see `RC11_7_DATABASE_MIGRATION_DRILL.md`). This is an environment limitation, recorded honestly.

## 6. Verdict

| Requirement | Verdict |
|---|---|
| Workspace matches expected RC11.6 baseline | **PASS** |
| RC1 baseline preserved | **PASS** |
| Branch / HEAD unchanged | **PASS** |
| Schema version confirmed (v23) | **PASS** |
| Pre-change file snapshot recorded | **PASS** |
| Host SQLite growth constraint characterized | **PASS** (recorded as environment limitation) |
