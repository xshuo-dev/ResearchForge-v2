# Contributing to ResearchForge

ResearchForge is a private repository. Contributions flow through pull requests —
there is no direct commit to `main`.

Read [GIT_WORKFLOW.md](GIT_WORKFLOW.md) for the branching model and
[BRANCH_PROTECTION.md](BRANCH_PROTECTION.md) for what is enforced server-side.

---

## 1. Branch and PR model (summary)

- **`main`** — stable, release-ready. **Never commit or push to `main` directly.**
- **`develop`** — integration branch. All changes land here via merged PRs.
- Feature branches — `feature/…`, `fix/…`, `refactor/…`, `docs/…` — branch off
  `develop` and are merged back into `develop`.

Details, including the merge-back-to-`main` step, are in
[GIT_WORKFLOW.md](GIT_WORKFLOW.md).

---

## 2. Code style

### Python

- Follow **PEP 8**; keep lines reasonably short and indentation consistent.
- Use type hints on public functions and data structures.
- Modules under `runtime/` are the core; keep them focused and avoid cross-imports
  that create cycles.
- Prefer small, testable units. Side effects (network, filesystem, process spawn)
  should be injectable or gated.
- No inline secrets. Read configuration from the environment; see §6.

### TypeScript / React

- Run `npm run typecheck` — the project must type-check cleanly before a PR.
- Prefer functional, compositional components; keep UI state close to where it is
  used.
- Do not add a bundler/dependency change without confirming the build still works
  (`npm run build:desktop`, `npm run build:web`).

### Rust (desktop shell)

- `cargo test --release` must pass in `apps/desktop/src-tauri`.
- Keep Tauri capabilities/permissions minimal; do not widen them without a
  security review.

### General

- Keep changes minimal and focused on the stated goal.
- Update documentation and the `.env.example` when you add configuration.
- Match the surrounding style of the file you are editing.

---

## 3. Commit message format

We use **Conventional Commits**. This keeps history readable and makes release
notes and reverts predictable.

```
<type>(<optional scope>): <short summary>
```

Allowed types:

| Type | Use for |
| --- | --- |
| `feat` | new user-facing capability |
| `fix` | bug fix |
| `refactor` | restructure without changing behaviour |
| `docs` | documentation only |
| `test` | tests / test fixes |
| `build` | build, tooling, dependency changes |
| `ci` | CI configuration |
| `chore` | maintenance, housekeeping |
| `perf` | performance improvements |
| `security` | security hardening / fixes |

Rules:

- Summary is **lowercase**, imperative mood, ≤ 72 characters, no trailing period.
- Scope is optional but encouraged when the change is localized (e.g. `thesis`,
  `harness`, `sidecar`, `workbench-ui`).
- Use a blank line between the header and the body; wrap the body at ~72 chars.
- Reference issues/PRs in the footer, e.g. `Refs: #12`.

Examples:

```
feat(thesis): add evidence-graph claim verification stage

fix(sidecar): refuse non-loopback bind addresses

docs(contributing): document commit and PR conventions
```

---

## 4. Pull request rules

**Every change goes through a PR.** A PR is ready to merge when:

1. **Base branch** is `develop` (never `main`, unless explicitly requested by the
   owner for a release).
2. **Branch name** follows the convention
   (`feature/…`, `fix/…`, `refactor/…`, `docs/…`).
3. **Description** explains what changed, why, and how it was verified. Link the
   related task or issue.
4. **Tests** — you added or updated tests for the behaviour, and the relevant test
   suites pass (see §5).
5. **Review** — at least one approval from a collaborator (or the owner). The
   owner reviews architecture-affecting changes.
6. **No secrets** — the PR passes secret scanning (see §6).
7. **No unrelated changes** — keep the PR focused; split unrelated work.

**PR checklist**

- [ ] Branch is named per convention and based on `develop`
- [ ] Commit messages follow Conventional Commits
- [ ] Tests added/updated and passing
- [ ] `npm run typecheck` (and `cargo test` for Rust) pass, if applicable
- [ ] No secrets, tokens, or personal data in the diff
- [ ] Docs / `.env.example` updated if configuration changed
- [ ] No build artifacts, caches, or local evidence committed

---

## 5. Test requirements

- **Run the tests relevant to your change** before opening the PR, then the
  broader suite.

```bash
python -m pytest tests/unit              # fast, no network
python -m pytest tests/security          # security-sensitive behaviour
python -m pytest tests/integration
python -m pytest tests/cloud
python -m pytest tests/runtime-integration
```

- Tests marked **`realnetwork`** call live external registries (Crossref/OpenAlex)
  and are **skipped when unreachable** (see `pytest.ini`). Do not treat that skip
  as a pass; run them when the network is available if your change touches
  literature retrieval.
- **Front end:** `npm run typecheck` must pass; run the build if you touched build
  config or dependencies.
- **Desktop shell:** `cargo test --release` in `apps/desktop/src-tauri`.

A PR that breaks existing tests will not be merged.

---

## 6. API and configuration security

This is a **private** research platform — treat all credentials as sensitive.

- **Never commit secrets.** No API keys, tokens, passwords, private keys,
  connection strings, or session data in any tracked file.
- **`.env` is git-ignored.** Configure locally by copying `.env.example` to
  `.env`. When you add a new configuration variable, document it in
  `.env.example` **without** a real value.
- **Keys come from the environment.** Code reads provider keys via
  `RF_LLM_KEY_ENV` and similar; do not hard-code a key.
- **The sidecar is loopback-only** and requires a ≥32-character token
  (`RF_SIDECAR_TOKEN`). Do not relax this.
- **Run secret scanning before pushing** (e.g. `gitleaks` or `detect-secrets`).
  Commit hooks, if enabled, will block detected secrets.
- **Rotation rule:** if a real secret ever reaches a commit or history, treat it
  as compromised and **rotate it immediately**. `.gitignore` does not remove
  secrets that are already committed.
- **Do not add real values to `.env.example`, README, docs, or tests** — use
  obvious placeholders (e.g. `sk-test`, `stub-key`) only in tests.

---

## 7. Database migrations

The cloud control plane uses versioned SQL migrations under `runtime/cloud/migrations/`.

- **Add a new migration file** with the next sequence number
  (e.g. `0007_….sql`). Never edit or renumber an already-applied migration.
- **One logical change per migration.** Keep migrations additive and reversible
  where practical.
- **Update the migration tests** (`tests/cloud/test_migrations.py`) and run them.
- **Do not perform destructive changes** (column drops, data deletions) in the same
  migration as a schema change; split them and confirm with the owner.
- Ensure the migration applies cleanly on a fresh database, not just on an
  upgraded one.
- Desktop/sidecar storage is SQLite; schema changes there must also be
  backward-compatible with existing local databases.

---

## 8. Architecture and large changes

**Architecture changes must be discussed before implementation.**

This includes, but is not limited to:

- New or changed runtime subsystems (harness, thesis pipeline, sidecar protocol).
- Changes to the desktop ↔ sidecar boundary or the contracts in
  `packages/contracts`.
- New dependencies or major version bumps in the Python or Node toolchain.
- Changes to the cloud control plane data model or the deployment model.
- Any change that widens security-relevant surface (network bindings, filesystem
  access, MCP grants, installer signing).

**How to propose an architectural change**

1. Open a **design discussion** (issue or thread) describing the problem, the
   proposed approach, alternatives considered, and the migration/rollback plan.
2. Get the owner's agreement **before** writing substantial code.
3. Once agreed, implement behind a feature branch and present it as a PR that
   references the approved design discussion.

---

## 9. Direct changes to `main`

**Direct commits and force-pushes to `main` are forbidden.**

- `main` is protected: it accepts changes only through merged pull requests.
- See [BRANCH_PROTECTION.md](BRANCH_PROTECTION.md) for the server-side rules.
- Release merges from `develop` to `main` are performed by the owner after
  confirmation that the suite is green.

---

## 10. Local pre-push checklist

Before you push a feature branch:

```bash
git status                      # no unintended files staged
git diff --check               # no whitespace errors
python -m pytest tests/unit    # relevant tests pass
npm run typecheck               # front end type-checks (if touched)
gitleaks detect --redact        # no secrets in the diff (if available)
```

Confirm that no local build artifacts, caches, `.env` files, tokens, or personal
data are staged. If unsure, stop and ask.
