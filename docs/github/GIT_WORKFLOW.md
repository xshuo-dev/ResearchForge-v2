# ResearchForge Git Workflow

This document defines the branching model and the day-to-day collaboration
process for the ResearchForge repository. It complements
[CONTRIBUTING.md](CONTRIBUTING.md) (rules and standards) and
[BRANCH_PROTECTION.md](BRANCH_PROTECTION.md) (server-side enforcement).

---

## 1. Branches

### Long-lived branches

| Branch | Role | Accepts |
| --- | --- | --- |
| `main` | **Stable / release** branch. Always in a releasable state. | Only via merged PR (release/stable merges). **No direct commits.** |
| `develop` | **Integration** branch. Latest completed work. | Merged feature/fix/refactor PRs. |

### Feature branches (short-lived)

Created from `develop`, merged back into `develop`, then deleted.

| Prefix | Use for | Example |
| --- | --- | --- |
| `feature/` | New capability | `feature/literature-verification` |
| `fix/` | Bug fixes | `fix/sidecar-token-validation` |
| `refactor/` | Restructuring without behaviour change | `refactor/harness-scheduler` |
| `docs/` | Documentation only | `docs/deployment-runbook` |

**Naming rules**

- Use lowercase letters, digits and hyphens; keep names short and descriptive.
- Keep the prefix lowercase and the descriptive part in English.
- Never branch directly from `main` for normal work — always from `develop`.

---

## 2. The collaborative loop

```
develop ─────┬──────────────────────────────────────────────┐
             │                                              │
             ├──► feature/xxx  ── work ──► PR ── review ──► │
             │                                          merge │
             └──────────────────────────────────────────────┘
                                                              │
                                                              ▼
                                                     (release ready)
                                                              │
                                                              ▼
                                                                main
```

### Step-by-step

1. **Start from `develop`**

   ```bash
   git fetch origin
   git checkout develop
   git pull --ff-only origin develop
   ```

2. **Create a feature branch**

   ```bash
   git checkout -b feature/your-change
   ```

3. **Work on the branch** — make focused commits following
   [Conventional Commits](CONTRIBUTING.md#3-commit-message-format).

4. **Run the relevant tests** before asking for review

   ```bash
   python -m pytest tests/unit
   npm run typecheck          # if the front end changed
   cargo test --release        # if the desktop shell changed
   ```

5. **Commit and push** the branch (no force-push; see §5)

   ```bash
   git add <specific files>
   git commit -m "feat(scope): what this does"
   git push -u origin feature/your-change
   ```

6. **Open a Pull Request** from `feature/your-change` → **`develop`**,
   following the [PR rules](CONTRIBUTING.md#4-pull-request-rules).

7. **Review** — collaborators review and approve. Address feedback with new
   commits (or amended commits if the owner prefers a tidy history).

8. **Merge into `develop`** — after at least one approval and green tests.
   Merge with a **squash** or **merge commit**; do not use rebase to rewrite
   shared history.

9. **Delete the feature branch** after merging (locally and on the remote).

10. **Release to `main`** — performed by the owner when `develop` is stable:

   ```bash
   git checkout main
   git pull --ff-only origin main
   git merge --no-ff develop
   # tag the release
   git tag -a v0.1.0 -m "release 0.1.0"
   git push origin main --tags
   ```

---

## 3. Keeping branches up to date

Prefer **rebase-onto / merge-from** `develop` into your feature branch so it
contains the latest integration work:

```bash
git fetch origin
git checkout feature/your-change
git merge origin/develop      # or: git rebase origin/develop
# resolve any conflicts, re-run tests, then push
```

If you rebase a branch that others are using, coordinate first — a rebase
changes commit hashes and requires a force-push.

---

## 4. Commit hygiene

- **One logical change per commit.** Small, reviewable commits are easier to
  review, bisect, and revert.
- **Follow Conventional Commits** — see
  [CONTRIBUTING.md §3](CONTRIBUTING.md#3-commit-message-format).
- **Do not commit** build output, caches, `.env`, secrets, or local evidence
  (see [.gitignore](../.gitignore)).
- **Verify before push** with `git diff --check` and a secret scan.

---

## 5. Push rules

| Operation | Allowed |
| --- | --- |
| Normal push to your feature branch | ✅ Yes |
| `git push --force` / `--force-with-lease` to `main` or `develop` | ❌ **Forbidden** |
| Force-push to a shared feature branch | ⚠️ Only after coordinating with collaborators |
| `git reset --hard` to rewrite local history | ❌ Avoid; prefer revert / new commits |
| `git filter-repo` / history rewrite | ❌ Forbidden without explicit owner approval |

**Branch protection forbids force-pushes to `main` and `develop`** — see
[BRANCH_PROTECTION.md](BRANCH_PROTECTION.md).

---

## 6. Resolving conflicts

- Resolve conflicts in the **feature branch**, not on `main` or `develop`.
- After resolving, re-run the affected tests.
- Commit the conflict resolution with a clear message (e.g.
  `fix(scope): resolve conflicts with develop`).
- If a conflict indicates an architectural divergence, stop and discuss rather
  than merging blindly.

---

## 7. Releases

- Releases are cut from `main`.
- `main` is updated only by the owner after `develop` is confirmed stable.
- Tag every release (`vX.Y.Z`) and keep the tag immutable.
- Record release readiness and acceptance evidence under `docs/` and
  `evidence/` (reviewing anything that might contain personal data or secrets
  before it is committed).

---

## 8. Two-person collaboration

With a small team, the workflow stays the same but roles are explicit:

- **Owner** — repository owner; final approval on architecture changes,
  releases, and `main`; manages branch protection and collaborator access.
- **Collaborator(s)** — write/merge permissions on `develop` and feature
  branches; open PRs and participate in review.

**Working in parallel safely**

- Each person works on their own feature branch based on the latest `develop`.
- Keep branches short-lived and merge promptly to avoid long divergence.
- Communicate overlapping areas before both start; split work at a natural
  boundary (e.g. one subsystem per branch).
- Review each other's PRs; at least one approval is required before merge.

---

## 9. Quick reference

```bash
# start
git checkout develop && git pull --ff-only origin develop
git checkout -b feature/xxx

# work + test
python -m pytest tests/unit
git add . && git commit -m "feat(scope): description"
git push -u origin feature/xxx

# keep in sync
git fetch origin && git merge origin/develop

# after merge (delete branch)
git checkout develop && git pull --ff-only origin develop
git branch -d feature/xxx
git push origin --delete feature/xxx
```
