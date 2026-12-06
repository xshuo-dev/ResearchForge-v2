# Sideline Recovery Report (RF-MASTER-BASELINE-01 / P3)

Executed: 2026-12-01
Target: `E:\ResearchForge-V2-SideLine` (historical V2 P3/P4 line)
Precondition: P1 backup gate PASS (`BACKUP_AND_RECOVERY_REPORT.md`).

## 1. Starting condition

- 2,492 tracked files deleted from disk (partial checkout).
- `apps/web`, `apps/desktop`, `deploy`, `third_party` entirely absent.
- Schema stops at v24; no RC6.x–RC20 code.

## 2. Classification method

For every deleted path outside `evidence/` (95 files):

1. read the blob id at sideline `HEAD:path`;
2. hash the same path in the mainline working tree (`git hash-object`);
3. compare.

- **A** — identical to mainline: HEAD is the correct version, deletion is accidental → restore from HEAD.
- **B** — differs from mainline: two live versions exist → do NOT overwrite; record diff.
- **C** — no mainline counterpart, or generated artifact (`evidence/**`) whose "correct" version cannot be established → do not restore.

Full machine-readable result: `SIDELINE_RECOVERY_CLASSIFICATION.csv`.

## 3. Result

| Class | Files | Action |
|---|---|---|
| A | 92 | restored from sideline `HEAD` |
| B | 3 | left deleted; divergence recorded below |
| C | 2,397 (all under `evidence/`) | left deleted; recoverable from backed-up `.git` |

### 3.1 A-class restore (executed)

Restored with `git archive HEAD -- <A paths> | tar -x -C <sideline>` so no `checkout`, `reset`
or index mutation was performed. Archive kept at
`E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\reports\sideline_A_restore.tar` (1,187,840 bytes).

Verification:

```
git status entries: 2663 -> 2571   (exactly -92)
remaining deleted:  2492 -> 2400
hash mismatches among restored files: 0 of 92
apps/web exists=True  apps/desktop exists=True  deploy exists=True  third_party exists=True
```

### 3.2 B-class (not restored, by design)

| Path | Sideline HEAD | Mainline |
|---|---|---|
| `apps/desktop/src-tauri/src/lib.rs` | `2168a68a…` | `98465333…` |
| `apps/desktop/src/client.ts` | `8858b9d9…` | `e4e2d716…` |
| `apps/web/src/main.tsx` | `a5adc42f…` | `58f728d4…` |

These three carry RC19/RC20-era mainline changes that the sideline HEAD predates. Restoring the
HEAD blob would silently roll the product back, so they stay deleted in the sideline. The
mainline versions are authoritative and are preserved in the P1 backup.

### 3.3 C-class (evidence artifacts)

`evidence/**` (2,397 files, incl. `p7_restore_drill/` 2,228 files and 65 screenshots) is
generated acceptance evidence. Its "correct" state cannot be established, and the content is
fully recoverable from the backed-up `.git` object database (verified in P1). Not restored.

## 4. Post-recovery state

- Sideline is no longer a broken partial checkout for product source: `apps/`, `deploy/`,
  `third_party/` and root manifests exist again.
- Sideline still cannot run the product: schema stops at v24 and RC6.x–RC20 modules are absent.
  It remains a historical line, **not** a release candidate.
- No file was copied from mainline into sideline; restoration came from sideline's own HEAD.
- No commit, push, reset, clean, rebase or merge was executed.

## 5. Conclusion

Sideline recovery: **PARTIAL** — accidental source deletions repaired (A), version conflicts
and generated evidence deliberately preserved as-is (B/C). This is the intended end state:
the sideline is safe to keep as an archive, and the mainline remains the only release line.
