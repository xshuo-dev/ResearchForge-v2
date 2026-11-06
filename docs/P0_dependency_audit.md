# P0-A — Dependency Audit

- **Closure:** 200 packages, **0 unresolved**
- **Target:** CPython **3.12.14** / `win_amd64` / `cp312`
- **Raw evidence:** [`evidence/wheels_manifest.json`](../evidence/wheels_manifest.json), [`evidence/p0a_licenses.json`](../evidence/p0a_licenses.json), [`evidence/sdist_builds.json`](../evidence/sdist_builds.json), [`evidence/logs/pip_install_offline.log`](../evidence/logs/)
- **Tooling:** [`scripts/fetch_wheels.py`](../scripts/fetch_wheels.py) (resolver), [`scripts/build_sdist_wheel.py`](../scripts/build_sdist_wheel.py) (sdist→wheel), [`scripts/license_audit.py`](../scripts/license_audit.py) (licence roll-up)

---

## 1. Why this closure was resolved by hand

`pip install` cannot download in this environment (§3/§5 of
[`P0_environment.md`](P0_environment.md)), and `uv` cannot run at all. pip can
still *install local wheels*, therefore the plan is:

```
resolve + download (urllib, pure in-process)  ->  .wheels/
install (pip, offline)                        ->  .venv/
```

`scripts/fetch_wheels.py` does the first half. It is deliberately a small
resolver, not a pip reimplementation:

- BFS discovery over `requires_dist`, then a fixed-point refinement loop that
  intersects constraints (`MAX_ROUNDS = 15`).
- Wheel selection is tag-filtered for `cp312`/`py3`/`abi3` on `win_amd64` +
  `any`.
- It records `sha256` (verified against PyPI) and licence metadata for every
  package, which is what makes §5 below possible at all.

Three real bugs it hit, kept documented in the script because they are easy to
reintroduce:

1. `requires_dist` lives under `data["info"]`, not at the top level of the PyPI
   JSON response.
2. **`/pypi/<name>/json` always returns the metadata of the *latest* version.**
   After selecting an older version, its requirements were still taken from the
   newest release. The per-version endpoint `/pypi/<name>/<version>/json` is
   required.
3. **Transitive extras.** Expanding only the *root* package's extras misses
   constraints contributed by extras requested deeper in the graph
   (`fastmcp[client,server]` pulls `mcp<2.0`). Fixed by collecting extras from
   the whole graph and expanding `{""} | extras` for every node.

The resolver is not trusted as a correct pip: **the acceptance test is that
`pip install --no-index --find-links=.wheels` succeeds and the resulting
environment imports and runs** (which it does — see
[`P0_real_execution.md`](P0_real_execution.md)).

---

## 2. Direct dependencies (the pinned roots)

| Package | Version | Why pinned |
|---|---|---|
| `openhands-sdk` | **1.60.1** | runtime core; `requires_python >=3.12` |
| `openhands-tools` | **1.60.1** | terminal / file-editor / task-tracker tools |
| `browser-use` | **0.11.13** | required `>=0.8.0` by `openhands-tools`; pinned to the last release without conflicting hard pins (§3) |
| `matplotlib` | **3.11.0** | the experiment's chart output (`result.png`) |
| `pytest` | **8.4.2** | test runner for `tests/runtime-integration` |

Resolved incidental versions worth knowing (full list in the manifest):

```
litellm 1.105.7      openai 2.54.0        pydantic 2.14.3
httpx 0.28.1         anyio 4.16.0         mcp 1.30.0
fastmcp 3.4.11       rich 15.0.0          psutil 7.2.2
numpy 2.5.4          pillow 13.0.0        websockets 16.1.1
agent-client-protocol 0.12.1               func-timeout 4.3.5
```

---

## 3. `browser-use` version conflict — the one real resolution decision

`openhands-tools` requires `browser-use>=0.8.0`. Releases from **0.12.0 onward**
hard-pin their whole graph:

```
anyio==4.12.1   click==8.3.x   google-auth==2.48.0   google-auth-oauthlib==1.2.4
mcp==1.26.0 / 2.1.1   openai==2.16.0 / 2.26.0   typing-extensions==4.15.0
```

Those pins are incompatible with what the rest of the closure needs
(`huggingface-hub` wants `click>=8.4.2`, `fastmcp-slim` wants `mcp>=2.3.0`,
`anyio>=4.16`). Per-version pin data was collected with
[`scripts/_probe_browseruse.py`](../scripts/_probe_browseruse.py).

**Decision: pin `browser-use==0.11.13`.** Measured `hard_pins = []` and 63
dependencies for that release, so it satisfies `>=0.8.0` while leaving the rest
of the graph solvable. This is a *pin*, not a fork — no source was modified.

**Risk carried forward.** 0.11.13 is not the newest line. If a future P-stage
needs a `browser-use` feature added after 0.12.0, the conflict returns and must
be resolved deliberately (e.g. by dropping `browser-use` from the default tool
set — P0-B runs with `enable_browser=False` — or by isolating it in a separate
process).

---

## 4. `func-timeout` 4.3.5 — the only sdist-only dependency

`openhands-tools` requires `func-timeout`; PyPI publishes **no wheel**, only
`func_timeout-4.3.5.tar.gz` (`sha256
74cd3c428ec94f4edfba81f9b2f14904846d5ffccc27c92433b8b5939b5575dd` —
verified). pip cannot build it here because the build backend needs subprocess
pipes.

`scripts/build_sdist_wheel.py` builds a compliant wheel **in-process** (no
subprocess, no `pip`, no setuptools): it reads `PKG-INFO` from the sdist as the
wheel `METADATA`, packages the `top_level` `*.py` files, and writes
`WHEEL`/`RECORD` itself.

```
wheel:  func_timeout-4.3.5-py3-none-any.whl  (12,169 bytes)
sha256: 001ef427454dc39f5cc17000856f0827a401dd5d9615e422dbffa72441313036
files:  func_timeout/{__init__,dafunc,exceptions,py2_raise,py3_raise,StoppableThread}.py
```

**Licence: LGPLv2** — see §5. This is the single most important compliance item
in the closure.

Note the wheel is *our* build, not PyPI's: the manifest marks it
`locally_built: true` with `sha256_matches_pypi: null`. It must be rebuilt and
re-verified if the product ever ships Python dependencies inside an installer.

---

## 5. Licence review

Full per-package data: [`evidence/p0a_licenses.json`](../evidence/p0a_licenses.json)
(`licence`, `licence_source`, `licence_evidence`, `copyleft` flags per package).

Distribution across the 200 packages (26 distinct licence strings):

| Licence | Count |
|---|---|
| MIT (`MIT` / `MIT License` / `MIT style`) | 85 |
| Apache (`Apache Software License` / `Apache-2.0`) | 56 |
| BSD variants | 41 |
| Python Software Foundation (`PSF`, `PSF-2.0`, `Apache-2.0 AND CNRI-Python`) | 5 |
| ISC | 2 |
| MPL-2.0 (and `MPL-2.0 AND MIT`) | 2 |
| permissive, one-off (`MIT-0`, `MIT-CMU`, `Unlicense`, `CC0-1.0 OR Apache-2.0`, `Apache-2.0 OR BSD-3-Clause`, `Apache-2.0 OR BSD-2-Clause`, `LicenseRef-Proprietary`, LGPLv2) | 8 |
| no licence metadata in wheel | **0** (3 resolved from upstream, below) |

### ⚠ Copyleft / non-open packages (4) — the compliance headline

| Package | Licence | Impact |
|---|---|---|
| **`lmnr-claude-code-proxy` 0.2.0** | **`LicenseRef-Proprietary`** | **Closed-source, compiled binary wheel** (`cp312-cp312-win_amd64`, no source, no licence text). Reached as a *hard, non-optional* dependency: `openhands-sdk` → `lmnr<0.8.0,>=0.7.60` → `lmnr-claude-code-proxy>=0.1.22`. Cannot be audited, cannot be vendored into a proprietary installer without a redistribution grant from the vendor, and its purpose (a "thin proxy server for Claude Code and Laminar tracing") suggests telemetry. **Blocker for a commercial release until resolved.** Options: confirm redistribution rights with the vendor; exclude it and verify the SDK still imports and traces-or-degrades; or replace SDK versions/pin an `lmnr` that does not pull it. |
| **`func-timeout` 4.3.5** | **LGPLv2** | Weak copyleft. Used unmodified as an imported library. Shipping in a desktop installer requires keeping it a separate, replaceable library, reproducing the LGPL text plus a modifications notice (we ship none), and offering the library source. **Action required before a commercial release.** |
| `certifi` 2026.10.23 | MPL-2.0 | File-level copyleft (CA bundle). Unmodified use is fine; distributing a *modified* file requires publishing that file. |
| `tqdm` 4.70.1 | MPL-2.0 AND MIT | Satisfy via the MIT option; keep notices. |

No GPL/AGPL package is present. No package forces source disclosure of
ResearchForge itself.

### Three packages ship no licence metadata

| Package | Resolved licence | How |
|---|---|---|
| `openhands-sdk` 1.60.1 | **MIT** | wheel has neither `License` field nor classifier nor `LICENSE` file; resolved from the `Project-URL` repository (`https://github.com/OpenHands/software-agent-sdk`) via the GitHub API (`license.spdx_id = MIT`) |
| `openhands-tools` 1.60.1 | **MIT** | same repository |
| `agent-client-protocol` 0.12.1 | **Apache-2.0** | repository `https://github.com/agentclientprotocol/python-sdk` |

This is a **supply-chain observation worth acting on**: a wheel that declares no
licence at all is indistinguishable from an unlicensed one to automated
compliance tooling. Record the resolution in the product's third-party notices.

---

## 6. Reproducibility

Recreating the environment from scratch is two commands:

```powershell
.\.venv\Scripts\python.exe scripts\fetch_wheels.py `
    "openhands-sdk==1.60.1" "openhands-tools==1.60.1" "browser-use==0.11.13" `
    "matplotlib==3.11.0" "pytest==8.4.2"
.\.venv\Scripts\python.exe -m pip install --no-index --find-links=E:/ResearchForge/.wheels `
    --no-cache-dir --disable-pip-version-check `
    "openhands-sdk==1.60.1" "openhands-tools==1.60.1" "browser-use==0.11.13" `
    "matplotlib==3.11.0" "pytest==8.4.2"
```

Pinning is total (every transitive version is in the manifest), and every wheel's
sha256 was verified against PyPI at download time — apart from
`func-timeout`, which is rebuilt locally and flagged.

`.wheels/` is not committed (size); the manifest is. It is enough to rebuild the
closure byte-identically.

---

## 7. Known issues carried into P0-B / later

| # | Issue | Severity | Note |
|---|---|---|---|
| D1 | **`lmnr-claude-code-proxy` is `LicenseRef-Proprietary`, closed-source binary, pulled in unconditionally** | **blocker (commercial release)** | `openhands-sdk` → `lmnr` → `lmnr-claude-code-proxy`; see §5 |
| D2 | `func-timeout` is LGPLv2 and locally rebuilt | **medium** | legal review needed before shipping |
| D3 | `browser-use` pinned to 0.11.13 (older line) | low | avoid upgrading without re-solving §3 |
| D4 | `litellm` cannot price `deepseek-v4-flash-0731` | low | `accumulated_cost` is always `0.0`; cost must come from a token×price table we own |
| D5 | `openhands-sdk`/`openhands-tools` declare no licence in-package | low | resolved to MIT from upstream; add to third-party notices |
| D6 | `python3` on PATH is a Windows Store stub (exit 9009) | low | scripts must call `.venv\Scripts\python.exe` explicitly |
| D7 | The user-level `pip.ini` points at a mirror returning 403 | low | always pass `--index-url https://pypi.org/simple` |
