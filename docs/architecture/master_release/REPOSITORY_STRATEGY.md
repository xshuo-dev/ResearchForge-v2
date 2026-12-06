# Repository Strategy

Status: authoritative from 2026-12-01 (RF-MASTER-BASELINE-01).

## 1. Two repositories, two roles

| Repository | Role | Release authority |
|---|---|---|
| `E:\ResearchForge` | **Mainline** — product development, RC12–RC20 delivery, RC21 productization, v1.0.0 candidate | **Yes — only release line** |
| `E:\ResearchForge-V2-SideLine` | Historical V2 P3/P4 experiment line + recovery object | No |

Both currently sit on branch `fix/thesis-workspace-delivery-rc1` at
`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`. Sharing a commit does **not** make them
interchangeable: their working trees, schemas and module sets diverge.

## 2. Non-negotiable rules

1. All release-bound code, migrations, tests and docs are written in the mainline only.
2. The sideline is never used as evidence that a release feature exists.
3. No whole-tree copy between repositories, in either direction.
4. No mixing of migration histories: mainline is at schema 32, sideline at 24. A tree copy
   would silently downgrade or corrupt the database contract.
5. The sideline may only receive *recovery* of its own HEAD content, never mainline features.
6. Runtime and model configuration are not switched as part of repository work.

## 3. Why not merge or rebase

- The sideline is missing 2,400 tracked files and all v25–v32 migrations; a merge would
  resurrect stale files over newer mainline versions (three such conflicts already exist in
  `apps/desktop/src-tauri/src/lib.rs`, `apps/desktop/src/client.ts`, `apps/web/src/main.tsx`).
- Both trees carry large uncommitted user work; any rebase/merge would rewrite it.
- There is no shared feature branch that would justify integration.

Decision: keep them separate. If sideline work is ever needed, port individual files by
explicit diff review, never by merge.

## 4. Git workflow for the release line

- Work stays on `fix/thesis-workspace-delivery-rc1` until an explicit branch decision is made.
- No commit, push, PR merge or tag without explicit user approval.
- Destructive commands (`reset --hard`, `clean`, `checkout -- .`, `restore .`, `stash`,
  `rebase`) are prohibited in this workspace.
- Every stage records: `git status --short` counts, HEAD, changed-file list, test evidence.

## 5. Backup policy

Backups live outside both repositories:
`E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\` (full trees, `.git`, desktop app data,
checksums, logs). Backup verification is a gate before any source modification.

## 6. GitHub upload policy

Upload preparation (sensitive-data scan, README/CHANGELOG, licence inventory, release notes)
is produced as a report. Actual `commit`, `push`, PR merge and GitHub Release require explicit
approval and are out of scope for autonomous execution.
