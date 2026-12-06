# P4 Rollback Plan — Research Capability Integration

**Status:** COMPLETE
**Date:** 2026-11-30
**Working directory:** `E:\ResearchForge`
**Branch / HEAD:** `fix/thesis-workspace-delivery-rc1` @ `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`

P4 introduced **new files** and **additive edits** to tracked files. It introduced **no schema migration**
and **no database change**. Rollback is therefore a clean, file-level operation with no data-recovery step.

## 1. Rollback model

Because P4 is additive, rollback = **remove the new files** + **restore the additively-modified tracked
files**. There is no database to revert. The three grouped categories:

| Category | Rollback action |
| --- | --- |
| New untracked files added by P4 | delete the files (and their test modules) |
| Tracked files modified additively by P4 | `git checkout -- <file>` to restore pre-P4 content |
| Documentation (`docs/architecture/p4/`) | delete or leave; no code impact |

## 2. Critical constraint: additive edits are entangled with the user's pre-existing uncommitted changes

`server.py` and several frontend files carry **pre-existing uncommitted edits from the user** that predate
P4 (the working tree already had modifications to `store.py`, `Models.tsx`, `literature.py`,
`budget.py`, etc. before P4 started). P4 changed these files **additively** inside the same files.

**Therefore `git checkout -- <file>` on a shared file is NOT a safe blunt rollback** — it would also discard
the user's own uncommitted work that P4 did not touch. The correct rollback must be **patch-level**, removing
only the P4 fragments, not a whole-file restore of entangled files.

Recommended safe procedure (see §4):

1. **Confirm the P4-only diff** using the SHA256 manifest and the additive-change descriptions.
2. For **new files**: delete directly (they are P4-owned).
3. For **shared files**: apply a reverse patch of only the P4 hunks (the added capability wiring, the
   SemanticScholar adapter block, the route additions, the Tauri commands, the nav/styles additions). Do not
   restore the whole file from HEAD if the user has uncommitted edits there.
4. For **P4-exclusive tracked files** (files P4 modified that the user had NOT touched): full
   `git checkout -- <file>` is safe.

## 3. P4-owned new files (delete to roll back)

These are entirely P4-introduced; deleting them removes the feature with no collateral:

| File | Purpose |
| --- | --- |
| `runtime\research\registry.py` | Capability registry |
| `runtime\research\capabilities.py` | 8 capability bindings |
| `packages\workbench-ui\src\components\pages\Capabilities.tsx` | Capability center UI |
| `tests\unit\test_p4_capability_registry.py` | registry unit tests |
| `tests\unit\test_p4_semantic_scholar.py` | Semantic Scholar unit tests |
| `tests\integration\test_p4_capability_routes.py` | capability route integration tests |
| `tests\integration\test_p4_research_pipeline.py` | end-to-end pipeline tests |

## 4. Additively-modified files (reverse only P4 hunks)

P4 fragments to remove in each file. These are the exact additions described in the P4 reports.

| File | P4 fragment to reverse | Rollback risk |
| --- | --- | --- |
| `runtime\thesis\literature.py` | Semantic Scholar adapter class + registration | Entangled with pre-existing edits — patch-level revert |
| `runtime\thesis\__init__.py` | Semantic Scholar export | Low — small additive export line |
| `runtime\thesis\service.py` | provider table entry | Low — single additive entry |
| `runtime\sidecar\server.py` | `self.capabilities` construction in sidecar | **Entangled** — patch-level revert, do not full-restore |
| `runtime\sidecar\research_routes.py` | 3 capability HTTP routes (`/v1/research/capabilities*`) | Route block is P4-additive; revert the capability branch |
| `packages\contracts\ts\types.ts` | capability TS types | Additive types — revert added type defs |
| `packages\contracts\ts\client.ts` | capability client methods | Additive — revert added methods |
| `apps\web\src\live-client.ts` | capability API client | Additive — revert added client methods |
| `apps\desktop\src\client.ts` | capability API client | Additive — revert added client methods |
| `apps\desktop\src-tauri\src\lib.rs` | 2 Tauri commands + handler | Additive commands — revert added commands |
| `packages\workbench-ui\src\Workbench.tsx` | Capability page registration | Additive route entry |
| `packages\workbench-ui\src\lib\nav.ts` | Capability nav item | Additive nav entry |
| `packages\workbench-ui\src\styles.css` | Capability page styles | Additive CSS block |

## 5. Step-by-step rollback procedure

Run from `E:\ResearchForge`. **Back up the current state first** (the working tree holds the user's
uncommitted edits — never `git clean` or `git checkout` broadly).

**Step 1 — snapshot current state (mandatory):**
```
git status --short > rollback_before_p4_status.txt
git diff > rollback_before_p4_full.diff
```
This preserves the ability to re-apply if rollback is mistaken.

**Step 2 — remove P4-owned new files:**
```
Remove-Item runtime\research\registry.py,
           runtime\research\capabilities.py,
           packages\workbench-ui\src\components\pages\Capabilities.tsx,
           tests\unit\test_p4_capability_registry.py,
           tests\unit\test_p4_semantic_scholar.py,
           tests\integration\test_p4_capability_routes.py,
           tests\integration\test_p4_research_pipeline.py
```

**Step 3 — reverse P4 fragments in shared files.**
For each file in §4, remove only the P4-described additions. If a file had NO pre-existing user edit and
P4 was its only change, `git checkout -- <file>` is safe. For entangled files (`server.py`,
`literature.py`), apply a targeted reverse patch of the P4 hunks — **do not** full-restore from HEAD.

**Step 4 — remove P4 docs (optional, non-functional):**
```
Remove-Item -Recurse docs\architecture\p4
```

**Step 5 — verify rollback:**
```
python -m pytest tests/unit -q
python -m pytest tests/integration -q
```
Confirm the P4 test modules are gone (collection skips them) and that the remaining suite returns to the
pre-P4 baseline (513 passed, 1 skipped).

## 6. Database rollback

**Not required.** P4 added no migration and did not alter any table, index, trigger or row. `SCHEMA_VERSION`
stays at 25. No `backup_runs` or ReleaseService objects were touched. There is nothing to revert in SQLite.

## 7. Runtime / configuration rollback

**Not required.** The default Runtime remains OpenHands; P4 did not change provider config or keys. No
Runtime switch was performed.

## 8. Rollback verification criteria

- [ ] All §3 new files removed.
- [ ] All §4 P4 fragments removed; user's pre-existing edits intact (compare against `rollback_before_p4_status.txt`).
- [ ] `git status` reflects only the user's pre-P4 modifications.
- [ ] Unit suite returns to pre-P4 baseline (513 passed, 1 skipped); no P4 modules collected.
- [ ] `store.py` / ReleaseService / `backup_runs` unchanged.
- [ ] Default Runtime still OpenHands.

## 9. Rollback decision

**Rollback is low-risk and fully reversible.** Because P4 is additive with no schema or data change, a clean
rollback is achievable in minutes. The only caution is preserving the user's concurrent uncommitted edits
in shared files — hence the patch-level, not whole-file, revert for entangled files.
