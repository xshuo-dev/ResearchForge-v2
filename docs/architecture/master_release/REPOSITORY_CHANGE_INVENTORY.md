# Repository Change Inventory (RF-MASTER-BASELINE-01 / P0)

Generated: 2026-12-01 (Asia/Shanghai)
Mode: read-only evidence collection. No source, test, DB or Git state was modified.

## 1. Baseline verification (re-measured this round)

| Item | Mainline `E:\ResearchForge` | Sideline `E:\ResearchForge-V2-SideLine` |
|---|---|---|
| Branch | `fix/thesis-workspace-delivery-rc1` | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| HEAD commit time | 2026-11-26 22:33:51 +08:00 | same commit |
| RC1 ancestor `02cb69cf...` | still an ancestor (merge-base verified) | still an ancestor |
| `git status --short` entries | 237 | 2663 |
| — modified (M) | 27 | 20 |
| — untracked (??) | 210 | 151 |
| — deleted (D) | 0 | 2492 |
| `SCHEMA_VERSION` | 32 | 24 |
| Migrations present | v1..v32 continuous | v1..v24 only |
| Working tree size | 25.98 GB / ~368,124 files | 0.66 GB / ~6,735 files |
| `git fsck --full` | clean (dangling blobs only) | clean (dangling blobs only) |

`git fsck` evidence: `MAINLINE_FSCK_ERRORS.txt` / `SIDELINE_FSCK_ERRORS.txt` (both contain only `clean`).
Raw status snapshots: `MAINLINE_STATUS_INVENTORY.csv`, `SIDELINE_STATUS_INVENTORY.csv`,
`DELETED_FILES_INVENTORY.csv`, `UNTRACKED_FILES_INVENTORY.csv`,
`MAINLINE_UNSTAGED_DIFFSTAT.txt`, `MAINLINE_STAGED_DIFFSTAT.txt`,
`MAINLINE_REFLOG.txt`, `SIDELINE_REFLOG.txt`.

Staged changes: none in either repository (`MAINLINE_STAGED_DIFFSTAT.txt` is empty).

## 2. Mainline change distribution (237 entries)

| Area | Entries | Nature |
|---|---|---|
| `tests/` | 70 untracked | RC6.x–RC20 stage tests, not yet added to Git |
| `docs/` | 65 untracked | acceptance + architecture reports |
| `runtime/` | 33 untracked + 11 modified | Evidence Graph, verification, PDF, analysis, thesis, sidecar, adapters |
| `packages/` | 2 untracked + 11 modified | TS/Python contracts, workbench UI pages/nav/icons/styles |
| `apps/` | 3 modified | desktop Tauri allow-list, desktop client, web entry |
| repo root | ~40 untracked scripts/logs | ad-hoc diagnostics (`_diag*.py`, `*.ps1`), `SHA256SUMS*` |
| `tools/` | 1 untracked | local tooling |

Modified production files (27, full list):

```
.gitignore
apps/desktop/src-tauri/src/lib.rs
apps/desktop/src/client.ts
apps/web/src/main.tsx
packages/contracts/python/rf_contracts/__init__.py
packages/contracts/ts/client.ts
packages/contracts/ts/index.ts
packages/contracts/ts/types.ts
packages/workbench-ui/src/Workbench.tsx
packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx
packages/workbench-ui/src/components/pages/Models.tsx
packages/workbench-ui/src/components/pages/Projects.tsx
packages/workbench-ui/src/lib/icons.tsx
packages/workbench-ui/src/lib/nav.ts
packages/workbench-ui/src/styles.css
pytest.ini
runtime/adapters/openhands/adapter.py
runtime/adapters/openhands/events.py
runtime/harness/agent_runner.py
runtime/research/budget.py
runtime/sidecar/research_routes.py
runtime/sidecar/server.py
runtime/sidecar/store.py
runtime/supervisor/state.py
runtime/thesis/__init__.py
runtime/thesis/literature.py
runtime/thesis/service.py
```

Untracked source/test/docs of value (subset; full list in `UNTRACKED_FILES_INVENTORY.csv`):
`runtime/thesis/evidence_graph.py`, `literature_verify.py`, `pdf_extractor.py`,
`claim_verifier.py`, `quality_gate.py`, `collaboration.py`, `research_loop.py`,
`data_analysis.py`, `pdf_export.py`, `runtime/sidecar/research_routes.py`,
`tests/unit/test_rc*.py`, `tests/integration/test_rc*.py`, `docs/acceptance/RC*.md`,
`docs/architecture/RC*.md`.

Root-level untracked artifacts are diagnostic leftovers (`_diag*.py`, `_fix*.py`,
`*.ps1` window/screenshot probes, `dump*.ps1`, `shot.ps1`, `rf-debug.cjs`,
`MODEL_CALL_DIAGNOSIS.md`, `CODEX_DESKTOP_RECOVERY_REPORT.md`, `SHA256SUMS*`).
They are user files; they are preserved and are NOT deleted by this task.

## 3. Sideline change distribution (2663 entries)

Deletions (2492) by directory:

| Directory | Deleted tracked files |
|---|---|
| `evidence/p7_restore_drill` | 2228 |
| `evidence/screenshots` | 65 |
| `apps/desktop` | 49 |
| `evidence/logs` | 27 |
| `third_party/licences` | 20 |
| `evidence/test-appdata-backup-*` | 17 |
| `apps/web` | 6 |
| `deploy/scripts` | 6 |
| `deploy/systemd` | 4 |
| `deploy/postgres` | 2 |
| `evidence/p7_*.json`, `.env.example` | 11 |

Interpretation: the sideline working tree is a **partial checkout**. `apps/web`,
`apps/desktop`, `deploy` and `third_party` are absent from disk while still
tracked in HEAD; `evidence/` contains a large P7 restore-drill tree that was
removed from disk.

Consequence: the sideline cannot build or run the product (no web, no desktop,
no deploy assets, schema stops at v24). It remains a historical V2 P3/P4 line,
not a release candidate.

## 4. Cross-repository divergence

Both repos share the same HEAD commit, so the divergence is purely working-tree:

| Capability | Mainline | Sideline |
|---|---|---|
| `runtime/thesis/evidence_graph.py` | present | absent |
| `literature_verify.py` / `pdf_extractor.py` / `claim_verifier.py` | present | absent |
| `quality_gate.py` / `collaboration.py` / `research_loop.py` | present | absent |
| Schema v25–v32 | present | absent |
| `apps/web`, `apps/desktop`, `deploy` | present | deleted from disk |
| RC5.1 harness tests | 18/18 pass (historical) | 5 pass / 13 fail (historical) |

No file was copied between repositories during this audit.

## 5. Protection statement

- No `reset`, `clean`, `checkout --`, `restore`, `stash`, `rebase`, `merge`, commit or push was run.
- No tracked or untracked file was deleted or overwritten.
- Both repositories remain at HEAD `ca595a5e...` on `fix/thesis-workspace-delivery-rc1`.
- Backup gate (P1) is executed next; source modification is blocked until it passes.
