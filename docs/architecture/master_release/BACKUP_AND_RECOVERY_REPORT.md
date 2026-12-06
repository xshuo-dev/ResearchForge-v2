# Backup and Recovery Report (RF-MASTER-BASELINE-01 / P1)

Executed: 2026-12-01 (Asia/Shanghai)
Backup root: `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\`

## 1. Scope and method

| Target | Method | Result |
|---|---|---|
| Mainline working tree + `.git` | `robocopy /E /COPY:DAT /R:1 /W:1 /MT:16 /XJ` (no `/MIR`) | exit 1 = copied |
| Sideline working tree + `.git` | same, `/MT:8` | exit 1 = copied |
| Desktop app data (`%APPDATA%\com.researchforge.desktop`) | robocopy `/E` | exit 1 = copied |
| Git metadata evidence | status/refs/reflog/diffstat captured as files | done |

No `/MIR`, no delete flags, no purge. Source repositories were never written by the backup step.
Logs: `reports/mainline_robocopy.log`, `reports/sideline_robocopy.log`, `reports/appdata_robocopy.log`.

## 2. Integrity verification (measured, not asserted)

### 2.1 File count and total size

| Tree | Files | GB |
|---|---|---|
| `E:\ResearchForge` (source) | 368,137 | 25.98 |
| `...\mainline_full_backup` | 368,137 | 25.98 |
| `E:\ResearchForge-V2-SideLine` (source) | 6,735 | 0.66 |
| `...\sideline_full_backup` | 6,735 | 0.66 |

Counts and sizes are identical on both sides.

### 2.2 SHA-256 spot checks (source vs backup)

| File | Result |
|---|---|
| `.git\HEAD` | MATCH |
| `.git\index` | MATCH |
| `runtime\sidecar\store.py` | MATCH |
| `runtime\thesis\evidence_graph.py` | MATCH |
| `packages\...\Models.tsx` | MISMATCH — expected: backup holds the pre-RC21.2 user version (`as never`, `providerReady`), current file holds the authorized type fix. Original content preserved in backup. |
| sideline `.git\HEAD` | MATCH |

Full list: `checksums/SHA256SUMS.txt`.

### 2.3 Git metadata restore

```
git --git-dir=...\mainline_full_backup\.git rev-parse HEAD
-> ca595a5e34167f423c8aa1b764c03aa54b8dae1a
git --git-dir=...\sideline_full_backup\.git rev-parse HEAD
-> ca595a5e34167f423c8aa1b764c03aa54b8dae1a
```

Backed-up `.git` is readable and points at the expected commit in both repositories.

### 2.4 Sideline deleted-file recoverability

The sideline working tree is missing 2,492 tracked files. The content is preserved in the
backed-up object database; sampled blobs verified with `git cat-file -e`:

```
BLOB_OK 243387de84 apps/desktop/README.md
BLOB_OK a5726bcdb0 apps/desktop/THIRD_PARTY_NOTICES.md
BLOB_OK f4f05abdaa apps/desktop/index.html
BLOB_OK 898972ac52 apps/desktop/package-lock.json
BLOB_OK 69680385f3 apps/desktop/package.json
```

### 2.5 Restore drill (independent directory)

Drill A — `E:\RF_RESTORE_DRILL_20261201` (outside both repositories):

```
git -C <drill> rev-parse HEAD        -> ca595a5e34167f423c8aa1b764c03aa54b8dae1a
git -C <drill> status --short | wc   -> 2775 entries (subset restore: tracked-but-not-copied files appear as deleted, as expected)
python -c "import runtime.sidecar.store" -> SCHEMA 32
python -c "import runtime.thesis.evidence_graph" -> EvidenceGraphService
```

Drill B — `E:\ResearchForge\.work\restore_drill_20261201` (git-ignored, source-only copy):

```
python -m pytest tests/unit/test_rc5_harness_reliability.py -q
18 passed in 19.79s
```

The restored source tree executes and passes its reliability suite.

## 3. Environment finding (important for later stages)

`python.exe` in this environment can only write under `E:\ResearchForge`:

```
tempfile.gettempdir() -> E:\ResearchForge
open(r'E:\RF_RESTORE_DRILL_20261201\_tmp\t.txt','w') -> PermissionError [Errno 13]
```

Consequence: pytest cannot run in a tree outside `E:\ResearchForge` (no usable temp dir).
This is the real cause of the previously reported "sideline tests cannot run" condition —
it is an execution-environment restriction, not a sideline code defect.
All later test execution therefore uses the mainline tree, with temp dirs under `E:\ResearchForge`.

## 4. Gate decision

P1 backup gate: **PASS**.

- Complete copies exist for both repositories and the desktop app data.
- Counts, sizes and key hashes verified.
- Git metadata restorable and readable.
- Restored code executes and passes tests.

Source modification is now permitted within the RC21 scope.
