# ResearchForge Branch Protection

This document defines the **intended** branch-protection and repository rules for
`main` and `develop`, and how to verify them. It complements
[GIT_WORKFLOW.md](GIT_WORKFLOW.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

> **Status of this file:** these rules are the **configured target** for the
> GitHub repository. Because the repository had not yet been created at the time
> of writing (see [GITHUB_REPO_STATUS.md](GITHUB_REPO_STATUS.md)), the rules below
> are **NOT VERIFIED** until they are applied on GitHub and confirmed. Anything
> not actually confirmed is reported as such rather than claimed as done.

---

## 1. Configuration targets

### 1.1 `main` (stable)

| Rule | Target setting |
| --- | --- |
| Restrict pushes | **Enabled** — only the repository owner may push; everyone else requires a PR |
| Require pull request | **Enabled** — all changes to `main` via PR |
| Require review before merge | **Enabled** — **≥ 1** approving review |
| Dismiss stale reviews | **Enabled** — reviews are dismissed if new commits are pushed |
| Require review from a specific person | Owner (optional, owner-only approvals) |
| Require status checks to pass | **Enabled** — required checks must pass before merge |
| Require branches to be up to date | **Enabled** — require branch to be up to date with base before merge |
| Allow force pushes (`--force`, `--force-with-lease`) | **Disabled (forbidden)** |
| Allow deletion of branch | **Disabled** — `main` cannot be deleted |
| Require linear history | **Enabled** (squash/merge commits only) |
| Required checks | Test suite gates (e.g. `pytest`, `typecheck`, `cargo test`) once CI is configured |

### 1.2 `develop` (integration)

| Rule | Target setting |
| --- | --- |
| Restrict pushes | **Enabled** — collaborators push via PR, not direct commits |
| Require pull request | **Enabled** — all changes via PR |
| Require review before merge | **Enabled** — **≥ 1** approving review |
| Require status checks to pass | **Enabled** — required checks must pass |
| Require branches to be up to date | **Enabled** |
| Allow force pushes | **Disabled (forbidden)** |
| Allow deletion of branch | **Disabled** |

### 1.3 Feature branches (`feature/*`, `fix/*`, `refactor/*`, `docs/*`)

- No branch protection required (short-lived, owned by the author).
- **Force-push policy:** discouraged. If a branch is shared with another
  collaborator, coordinate before force-pushing; never force-push over a branch
  someone else is working on.

---

## 2. Enforced rules (what must never happen)

Regardless of the GitHub plan/settings, the following are **forbidden**:

- ❌ **Direct commits to `main`.**
- ❌ **Force-pushes to `main` or `develop`** (`git push --force`,
  `--force-with-lease`, `--force-with-lease=<ref>`).
- ❌ **Deletion of `main`.**
- ❌ **Bypassing required checks** to merge into `main` or `develop`.
- ❌ **Merging into `main` without the owner's release confirmation.**
- ❌ **History rewrites** (`git filter-repo`, aggressive rebases of shared
  branches) without explicit owner approval.

These are mirrored in the workflow
([GIT_WORKFLOW.md §5](GIT_WORKFLOW.md#5-push-rules)) so contributors follow them
locally as well.

---

## 3. Required checks ("重要分支要求测试通过")

Before merging into `develop` or `main`, the following must pass:

| Check | Command | Applies to |
| --- | --- | --- |
| Python tests | `python -m pytest tests/unit` | all changes |
| Security tests | `python -m pytest tests/security` | all changes |
| Integration tests | `python -m pytest tests/integration` | runtime changes |
| Cloud tests | `python -m pytest tests/cloud` | cloud changes |
| Type check | `npm run typecheck` | front-end changes |
| Rust tests | `cargo test --release` (in `apps/desktop/src-tauri`) | desktop shell changes |
| Secret scan | `gitleaks detect` / equivalent | all changes |

> **Note on CI:** at the time of writing, the repository does **not yet have a
> configured CI workflow** (`.github/workflows/` is not present in the local
> tree). Required checks therefore **cannot currently be verified on GitHub**.
> Until CI is configured, the required-check rule should be applied as a
> **manual pre-merge gate** enforced by the reviewer, and this limitation must be
> reported honestly rather than claimed as enforced.

---

## 4. Collaborator permissions

| Role | Owner | Collaborator (friend) |
| --- | --- | --- |
| Repository access | **Owner** | **Write** (not Admin) |
| Push to `main` | No (PR only) | No |
| Push to `develop` | No (PR only) | No |
| Open PRs | ✅ | ✅ |
| Approve PRs | ✅ | ✅ |
| Manage branch protection / settings | ✅ | ❌ |
| Manage collaborators / access | ✅ | ❌ |
| Delete `main` | ❌ (protected) | ❌ |

**Rules:**

- The friend receives **Write** permission — **never Admin**.
- Invitations are only sent **after the owner's explicit confirmation**, and only
  once the collaborator's GitHub username is known.
- If the GitHub plan does not support a particular branch-protection feature,
  this is reported as **BLOCKED / NOT AVAILABLE**, not silently skipped.

---

## 5. How to apply and verify (once the repo exists)

### Apply via the GitHub API / `gh` CLI

```bash
# Protect main
gh api repos/OWNER/ResearchForge/branches/main/protection \
  -X PUT \
  -f enforce_admins=false \
  -f required_status_checks='{"strict":true,"contexts":["pytest","typecheck"]}' \
  -f required_pull_request_reviews='{"required_approving_review_count":1,"dismiss_stale_reviews":true,"require_code_owner_reviews":false}' \
  -f allow_force_pushes=false \
  -f allow_deletions=false \
  -f required_linear_history=true

# Protect develop (same pattern)
gh api repos/OWNER/ResearchForge/branches/develop/protection -X PUT ...
```

### Invite a collaborator (Write)

```bash
gh api repos/OWNER/ResearchForge/collaborators/USERNAME \
  -X PUT -f permission=write
```

### Verify

```bash
# Confirm protection is active on both branches
gh api repos/OWNER/ResearchForge/branches/main/protection
gh api repos/OWNER/ResearchForge/branches/develop/protection

# Confirm collaborator role
gh api repos/OWNER/ResearchForge/collaborators/USERNAME
```

> Replace `OWNER` and `USERNAME` with the real GitHub logins. Run these **only
> after** the owner confirms the repository and the collaborator account.

---

## 6. Verification status

| Item | Status |
| --- | --- |
| Intended rules documented | **PASS** (this file) |
| GitHub repository created | **BLOCKED** — waiting for `gh` login (see [GITHUB_REPO_STATUS.md](GITHUB_REPO_STATUS.md)) |
| `main` protection applied on GitHub | **NOT VERIFIED** — not applied |
| `develop` protection applied on GitHub | **NOT VERIFIED** — not applied |
| Force-push / delete prevention confirmed | **NOT VERIFIED** — not applied |
| Required checks configured & passing | **NOT VERIFIED** — no CI workflow present |
| Collaborator invited with Write | **BLOCKED** — waiting for owner confirmation + friend's username |

**No branch-protection setting has been applied or verified yet. This file
states the target configuration; actual enforcement is pending repository
creation and will be confirmed with real `gh api` output before being marked
PASS.**
