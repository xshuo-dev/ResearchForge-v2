# P2 · Skills engine (P2-02 → P2-07)

Status: **PASS** for the six tasks below. Every claim here is backed by a test that runs
against the packaged built-in skill and a real sidecar process.

## What was built

| Task | Module | What it does |
|---|---|---|
| P2-02 | `runtime/extensions/skills.py` | Reads `SKILL.md` with a private front-matter parser (no YAML library): rejects anchors, aliases, tags, flow sequences, nested maps, duplicate keys, unknown keys, multi-document files, tabs and `!!` tags. |
| P2-03 | `runtime/extensions/skills.py` | `SkillIndex.scan()` reads at most 8 KiB per skill; `instructions()` loads and caps the body (512 KiB) on demand. |
| P2-04 | `runtime/extensions/installer.py` | SHA-256 pinned archives, staging directory, deterministic package build (`scripts/build_builtin_skills.py`), atomic `os.replace` install, receipt written beside the skill. |
| P2-05 | `runtime/extensions/installer.py` | Zip-slip, absolute paths, drive letters, Windows separators, symlink entries, per-file 4 MiB, total 32 MiB, 400-entry and 200× compression-ratio guards. |
| P2-06 | `runtime/extensions/registry.py` + sidecar routes | Real install of the built-in `literature-review` skill, enable/disable, instruction read, uninstall, persisted across restarts in SQLite `extensions` (schema v4). |
| P2-07 | `runtime/extensions/registry.py` | A skill script never runs implicitly: request → human decision → run, bound to the script path *and* its SHA-256; runs in the user's project directory, never inside the skill package. |

## Evidence

- `tests/unit/test_skill_parser.py` — 19 passed, 1 skipped (symlink case needs an elevated account).
- `tests/security/test_installer.py` — 15 passed (hash pin, zip-slip ×5, symlink, size, ratio, total budget, version pin, idempotent/force, uninstall, missing manifest).
- `tests/integration/test_skill_lifecycle.py` — 4 passed: full lifecycle through HTTP, script gating, undeclared script refusal, idempotent install across a sidecar restart.
- Full suite at commit `2d71d34`: **150 passed, 5 skipped in 48.42s**.

## Packaged skill

`runtime/skills/builtin/literature-review` (SKILL.md + references/method.md + scripts/collect_sources.py)
is frozen by `scripts/build_builtin_skills.py` into `runtime/skills/dist/literature-review.zip`,
SHA-256 `6278fbff1af686b6fe313f28938b1577e2485a539852bb1bd66b5516a13050e4`, 2883 bytes.
Rebuilding twice produces the same digest, which is what makes the pin meaningful.

## Honest boundaries

- Front-matter parsing is intentionally narrower than YAML. A skill that needs a richer
  manifest will be rejected rather than interpreted; the error names the offending line.
- The installer verifies and extracts; it never executes package content.
- A skill script runs as a normal local process with the sanitised environment. Approved
  by hash or not, this is **not** an OS sandbox — a malicious script approved by a human
  can still do what the current user can do. See `docs/security/P0C_SECURITY.md`.
